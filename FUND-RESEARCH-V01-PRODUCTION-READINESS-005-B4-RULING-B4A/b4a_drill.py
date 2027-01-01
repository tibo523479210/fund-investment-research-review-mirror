#!/usr/bin/env python3
"""B4-a deployment + fail-closed + backup/restore drill. Local only, ¥0, no model API.
Deploys audit service (loopback, personal-use B4 ruling) under
~/workspace/fund-research-audit/, runs drills, leaves service running."""
import hashlib, json, os, secrets, shutil, socket, stat, subprocess, sys
import tarfile, time, urllib.request, urllib.error
HOME = os.path.expanduser("~")
SCRIPTS = os.path.join(HOME, "workspace/custom-skills/fund-investment-research/scripts")
sys.path.insert(0, SCRIPTS)
from budget_guard import ed25519_sign, ed25519_public_key, RemoteAuditClient, AuditSinkError
from audit_service import AuditStore

BASE = os.path.join(HOME, "workspace/fund-research-audit")
DATA = os.path.join(BASE, "data"); KEYS = os.path.join(BASE, "keys")
PORT = 18443
R = []
def check(name, fn):
    try:
        detail = fn() or ""
        R.append({"name": name, "pass": True, "detail": str(detail)})
        print("PASS", name, detail)
    except Exception as e:
        R.append({"name": name, "pass": False, "error": repr(e)})
        print("FAIL", name, repr(e))
def expect_raises(fn):
    try: fn()
    except Exception as e: return type(e).__name__
    raise AssertionError("expected raise")

# --- deployment: dirs, seeds (0600), identities ---
os.makedirs(DATA, exist_ok=True); os.makedirs(KEYS, exist_ok=True)
os.chmod(BASE, 0o700); os.chmod(DATA, 0o700); os.chmod(KEYS, 0o700)
seeds = {}
for role in ("writer", "reader", "admin"):
    p = os.path.join(KEYS, f"{role}.seed")
    if os.path.exists(p):
        seeds[role] = bytes.fromhex(open(p).read().strip())
    else:
        seeds[role] = secrets.token_bytes(32)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, seeds[role].hex().encode()); os.close(fd)
    os.chmod(p, 0o600)
IDENT = {f"{r}-1": {"role": r, "public_key_hex": ed25519_public_key(seeds[r]).hex()}
         for r in seeds}
idf = os.path.join(BASE, "identities.json")
json.dump(IDENT, open(idf, "w"), indent=1)

def start():
    log = open(os.path.join(BASE, "service.log"), "ab")
    p = subprocess.Popen([sys.executable, os.path.join(SCRIPTS, "audit_service.py"),
        DATA, str(PORT), "--host", "127.0.0.1", "--identities", idf,
        "--allow-plaintext-loopback"], stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True)
    for _ in range(50):
        try: socket.create_connection(("127.0.0.1", PORT), 0.2).close(); return p
        except OSError: time.sleep(0.1)
    raise RuntimeError("service did not start")

def raw(method, path, cid=None, seed=None, body=b"{}", nonce=None):
    nonce = nonce or secrets.token_hex(8); ts = str(int(time.time()))
    h = {"Content-Type": "application/json"}
    if cid:
        msg = "|".join([method, path, hashlib.sha256(body).hexdigest(), ts, nonce]).encode()
        h.update({"X-Audit-Client": cid, "X-Audit-Timestamp": ts,
                  "X-Audit-Nonce": nonce,
                  "X-Audit-Signature": ed25519_sign(seed, msg).hex()})
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
        data=body if method != "GET" else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=5) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")

NONCE = "drill-" + secrets.token_hex(6)
proc = start()
pinned = AuditStore(DATA, IDENT).pubkeys()["all"]
client = RemoteAuditClient(f"http://127.0.0.1:{PORT}", pinned,
    writer_client_id="writer-1", writer_seed=seeds["writer"],
    reader_client_id="reader-1", reader_seed=seeds["reader"],
    allow_plaintext_loopback=True)

def t_enable_append_verify():
    r = client.append({"event": "b4_ruling_recorded",
        "ruling": "personal_single_user_threat_model; B4-a mandatory, "
                  "B4-b strongly_recommended_non_blocking, B4-c optional",
        "residual_risk": "local root can rewrite whole local audit chain; not prevented"})
    assert client.verify()
    return f"seq={r['seq']} entries={len(client.entries())} verify=True"
check("B4-a service enabled loopback, append+verify", t_enable_append_verify)

def t_perms():
    for role in seeds:
        m = stat.S_IMODE(os.stat(os.path.join(KEYS, f"{role}.seed")).st_mode)
        assert m == 0o600, (role, oct(m))
    for d in (BASE, DATA, KEYS):
        assert stat.S_IMODE(os.stat(d).st_mode) == 0o700, d
    # audit signing seed lives only in data dir, not held by client process config
    return "seeds 0600, dirs 0700"
check("permission isolation file modes", t_perms)

def t_role_isolation():
    body = json.dumps({"event": {"event": "evil"}}).encode()
    c1, _ = raw("POST", "/append", "reader-1", seeds["reader"], body)
    c2, _ = raw("POST", "/rotate", "writer-1", seeds["writer"], b"{}")
    c3, _ = raw("POST", "/append", "writer-1", seeds["reader"], body)  # wrong seed
    c4, _ = raw("POST", "/append")  # unauthenticated
    assert (c1, c2, c3, c4) == (403, 403, 403, 403), (c1, c2, c3, c4)
    return "reader-append/writer-rotate/wrong-seed/unauth all 403"
check("role isolation + auth fail-closed", t_role_isolation)

def t_reserved_replay_appendonly():
    before = len(client.entries())
    for f in ("seq", "prev_hash", "entry_hash", "signature", "_client", "_nonce"):
        body = json.dumps({"event": {"event": "evil", f: "x"}}).encode()
        c, _ = raw("POST", "/append", "writer-1", seeds["writer"], body)
        assert c == 403, (f, c)
    body = json.dumps({"event": {"event": "once"}}).encode()
    c1, _ = raw("POST", "/append", "writer-1", seeds["writer"], body, nonce=NONCE)
    c2, _ = raw("POST", "/append", "writer-1", seeds["writer"], body, nonce=NONCE)
    assert (c1, c2) == (200, 403), (c1, c2)
    for m in ("PUT", "DELETE", "PATCH"):
        c, _ = raw(m, "/append", "writer-1", seeds["writer"], body)
        assert c == 405, (m, c)
    assert len(client.entries()) == before + 1 and client.verify()
    return "reserved 403 zero-pollution, replay 403, PUT/DELETE/PATCH 405"
check("reserved-field/replay/append-only", t_reserved_replay_appendonly)

def t_nonloopback_refused():
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "audit_service.py"),
        DATA, "18444", "--host", "0.0.0.0", "--identities", idf],
        capture_output=True, text=True, timeout=10)
    assert p.returncode != 0 and "TLS+mTLS" in (p.stdout + p.stderr), p.stdout + p.stderr
    return "non-loopback plaintext bind refused (mTLS still required if exposed)"
check("non-loopback without mTLS refused", t_nonloopback_refused)

anchor_before = AuditStore(DATA, IDENT).anchor()
backup = os.path.join(BASE, "backup-b4a-drill.tar.gz")
def t_backup_restore():
    with tarfile.open(backup, "w:gz") as t: t.add(DATA, arcname="data")
    h = hashlib.sha256(open(backup, "rb").read()).hexdigest()
    dest = os.path.join(BASE, "restore-check")
    shutil.rmtree(dest, ignore_errors=True); os.makedirs(dest)
    with tarfile.open(backup) as t: t.extractall(dest)
    restored = AuditStore(os.path.join(dest, "data"), IDENT)
    assert restored.anchor() == anchor_before, (restored.anchor(), anchor_before)
    # tamper copy: edit one entry -> chain verification must detect
    lines = open(restored.log_path).read().splitlines()
    e = json.loads(lines[0]); e["event"] = "tampered"
    open(restored.log_path, "w").write(json.dumps(e) + "\n" + "\n".join(lines[1:]) + "\n")
    # client-side verify recomputes entry_hash (budget_guard.RemoteAuditClient.verify);
    # server append alone checks only seq/prev_hash continuity -- recorded limitation.
    def recompute_ok(ents):
        prev = "GENESIS"
        for i, e in enumerate(ents, 1):
            if e.get("seq") != i or e.get("prev_hash") != prev: return False
            body = {k: v for k, v in e.items() if k not in ("entry_hash", "signature")}
            if hashlib.sha256(json.dumps(body, ensure_ascii=False,
                    sort_keys=True).encode()).hexdigest() != e.get("entry_hash"):
                return False
            prev = e["entry_hash"]
        return True
    assert recompute_ok(restored.entries()) is False
    shutil.rmtree(dest)
    return f"backup sha256={h[:16]}… anchor match, tamper detected"
check("backup + restore anchor match + tamper detection", t_backup_restore)

def t_failclosed_and_recovery():
    global proc
    proc.terminate(); proc.wait(5)
    err = expect_raises(lambda: client.append({"event": "while-down"}))
    proc = start()  # recovery
    assert client.verify()
    anchor_after = AuditStore(DATA, IDENT).anchor()
    assert anchor_after == anchor_before, (anchor_after, anchor_before)
    r = client.append({"event": "b4a_drill_completed", "service_recovered": True})
    assert client.verify()
    return f"down->{err} (no receipt, fail-closed); restart anchor unchanged, seq={r['seq']}"
check("fail-closed when down + restart recovery anchor unchanged", t_failclosed_and_recovery)

# leave service running; record pid/port
open(os.path.join(BASE, "service.pid"), "w").write(str(proc.pid))
start_sh = os.path.join(BASE, "start-audit.sh")
open(start_sh, "w").write(
    "#!/bin/sh\n# Personal-use B4-a audit service (loopback only; expose only with mTLS = B4-c)\n"
    f"exec python3 {SCRIPTS}/audit_service.py {DATA} {PORT} --host 127.0.0.1 "
    f"--identities {idf} --allow-plaintext-loopback\n")
os.chmod(start_sh, 0o700)
summary = {"port": PORT, "pid": proc.pid, "data_dir": DATA,
           "anchor": AuditStore(DATA, IDENT).anchor(),
           "entries": len(client.entries()),
           "tests": R, "passed": sum(r["pass"] for r in R), "total": len(R)}
print(json.dumps(summary, ensure_ascii=False, indent=1))
json.dump(summary, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
          "drill-results.json"), "w"), ensure_ascii=False, indent=1)
sys.exit(0 if summary["passed"] == summary["total"] else 1)
