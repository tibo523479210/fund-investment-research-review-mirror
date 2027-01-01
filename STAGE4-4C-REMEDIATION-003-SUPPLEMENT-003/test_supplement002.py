"""SUPPLEMENT-002 attack tests (003 regression copy). Local stub only.
Adaptation for 003 F2: production=True callers now load config via
from_protected_file+pinned SHA256 (direct test config refused in
production); all other assertions unchanged."""
import datetime, hashlib, json, os, socket, subprocess, sys, tempfile
import threading, time, urllib.request, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "code"))
from budget_guard import (ed25519_sign, ed25519_public_key, TrustedBudgetConfig,
    RemoteAuditClient, AuditSinkError, canonical_cap_bytes, HardCapRefused)
from ledger import Ledger, BudgetExceeded
from per_request_caller import PerRequestCaller
from audit_service import AuditStore, build_server

R = []
def check(name, fn):
    try:
        fn(); R.append({"name": name, "pass": True}); print("PASS", name)
    except Exception as e:
        R.append({"name": name, "pass": False, "error": repr(e)})
        print("FAIL", name, repr(e))
def expect_raises(fn, exc=Exception):
    try: fn()
    except exc: return
    raise AssertionError("expected raise")

NOW = datetime.datetime(2027, 1, 2, 3, 0, tzinfo=datetime.timezone.utc)
CFG = {"budget_cny": {"total_per_run": 1.0,
        "roles": {"bull": .2, "bear": .2, "rebuttal": .2, "audit": .15,
                  "risk": .1, "chair": .15}, "reservation_ttl_seconds": 3600},
       "pricing_cny_per_million_tokens": {"input_offpeak": 1.0,
        "output_offpeak": 4.0, "peak_multiplier": 2.0,
        "verified_at": "2027-01-01", "valid_days": 90},
       "model": {"provider_ref": "deepseek"}}
TMP = tempfile.mkdtemp(prefix="supp002-")
CODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code")
ACCT = hashlib.sha256(b"acct").hexdigest()
SUB = hashlib.sha256(b"subkey").hexdigest()
VER_SEED = bytes([7] * 32)
VERIFIERS = {"verifier-1": ed25519_public_key(VER_SEED).hex()}

def evidence_bytes(**over):
    ev = {"provider": "deepseek", "account_id_hash": ACCT,
          "subkey_id_hash": SUB, "cap_micro": 500_000,
          "cap_kind": "per_request", "currency": "CNY",
          "quota_version": "qv1", "evidence_source_type": "synthetic_test"}
    ev.update(over)
    return json.dumps(ev, sort_keys=True).encode()
def make_att(ev=None, **over):
    ev = ev if ev is not None else evidence_bytes()
    att = {"attestation_id": "ATT-1", "provider": "deepseek",
           "account_id_hash": ACCT, "subkey_id_hash": SUB,
           "cap_micro": 500_000, "cap_kind": "per_request",
           "currency": "CNY", "scope_research_key": "syn-fund-001",
           "scope_model": "deepseek-flash", "evidence_ref": "evidence://q1",
           "evidence_sha256": hashlib.sha256(ev).hexdigest(),
           "evidence_source_type": "synthetic_test",
           "verification_method": "synthetic_test", "quota_version": "qv1",
           "verifier_id": "verifier-1",
           "issued_at": (NOW - datetime.timedelta(hours=1)).isoformat(),
           "expires_at": (NOW + datetime.timedelta(hours=12)).isoformat(),
           "nonce": "n1"}
    att.update(over)
    att["verifier_signature"] = ed25519_sign(VER_SEED, canonical_cap_bytes(att)).hex()
    return att
def make_caller(att, transport, ev=None, production=False, registry=None,
                store=None, expected=True):
    led = Ledger(CFG, "s2", store_path=store or f"{TMP}/led-{os.urandom(4).hex()}.json",
                 research_key="SYN-FUND-001", now_fn=lambda: NOW)
    kw = dict(hard_cap_attestation=att, trusted_verifiers=VERIFIERS,
              hard_cap_evidence_bytes=ev if ev is not None else evidence_bytes(),
              now_fn=lambda: NOW, production_mode=production,
              revocation_registry=registry if registry is not None else
                  {"revoked_attestation_ids": [], "revoked_evidence_sha256": [],
                   "quota_versions": {ACCT: "qv1"}})
    if expected:
        kw.update(expected_provider="deepseek", expected_account_id_hash=ACCT,
                  expected_subkey_id_hash=SUB)
    if production:
        cfgp = f"{TMP}/trusted-cfg-{os.urandom(4).hex()}.json"
        raw = json.dumps({"template_overhead_tokens": 256,
            "max_input_token_bound": 10000,
            "provider_hidden_prompt_allowance_tokens": 128}).encode()
        open(cfgp, "wb").write(raw)
        cfg = TrustedBudgetConfig.from_protected_file(
            cfgp, hashlib.sha256(raw).hexdigest())
    else:
        cfg = TrustedBudgetConfig(256, 10000, 128)
    return PerRequestCaller(led, transport, cfg, **kw), led
def ok_transport(sent, usage=(100, 50)):
    def tr(payload):
        sent.append(payload)
        return {"model": "deepseek-flash",
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
    return tr

# ---- audit service fixture ----
W_SEED, R_SEED, A_SEED = bytes([11]*32), bytes([12]*32), bytes([13]*32)
IDENT = {"writer-1": {"role": "writer", "public_key_hex": ed25519_public_key(W_SEED).hex()},
         "reader-1": {"role": "reader", "public_key_hex": ed25519_public_key(R_SEED).hex()},
         "admin-1": {"role": "admin", "public_key_hex": ed25519_public_key(A_SEED).hex()}}
def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def start_audit(rate=None):
    d = tempfile.mkdtemp(dir=TMP); port = free_port()
    idf = os.path.join(d, "identities.json"); json.dump(IDENT, open(idf, "w"))
    proc = subprocess.Popen([sys.executable, os.path.join(CODE, "audit_service.py"),
        d, str(port), "--identities", idf, "--allow-plaintext-loopback"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    store = AuditStore(d, IDENT)
    pinned = store.pubkeys()["all"]
    client = RemoteAuditClient(f"http://127.0.0.1:{port}", pinned,
        writer_client_id="writer-1", writer_seed=W_SEED,
        reader_client_id="reader-1", reader_seed=R_SEED,
        allow_plaintext_loopback=True)
    return proc, d, port, client

def raw_signed(port, method, path, cid, seed, body=b"", nonce=None, ts=None):
    nonce = nonce or os.urandom(8).hex(); ts = str(ts or int(time.time()))
    msg = "|".join([method, path, hashlib.sha256(body).hexdigest(), ts, nonce]).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
        data=body if method == "POST" else None, method=method,
        headers={"Content-Type": "application/json", "X-Audit-Client": cid,
                 "X-Audit-Timestamp": ts, "X-Audit-Nonce": nonce,
                 "X-Audit-Signature": ed25519_sign(seed, msg).hex()})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")

def t_audit_auth_roles_replay():
    proc, d, port, client = start_audit()
    try:
        # unauthenticated write refused
        req = urllib.request.Request(f"http://127.0.0.1:{port}/append",
            data=b'{"event":{"x":1}}', method="POST")
        try:
            urllib.request.urlopen(req, timeout=5); raise AssertionError("unauth ok")
        except urllib.error.HTTPError as e: assert e.code == 403
        # reader cannot write; writer cannot read/rotate; admin rotates
        body = json.dumps({"event": {"x": 1}}).encode()
        assert raw_signed(port, "POST", "/append", "reader-1", R_SEED, body)[0] == 403
        assert raw_signed(port, "GET", "/entries", "writer-1", W_SEED)[0] == 403
        assert raw_signed(port, "POST", "/rotate", "writer-1", W_SEED, b"{}")[0] == 403
        # forged signature (wrong seed for writer id)
        assert raw_signed(port, "POST", "/append", "writer-1", R_SEED, body)[0] == 403
        # legit append + replay same nonce refused
        code, r1 = raw_signed(port, "POST", "/append", "writer-1", W_SEED, body, nonce="fixed1")
        assert code == 200 and r1["seq"] == 1
        assert raw_signed(port, "POST", "/append", "writer-1", W_SEED, body, nonce="fixed1")[0] == 403
        # stale timestamp refused
        assert raw_signed(port, "POST", "/append", "writer-1", W_SEED, body,
                          ts=int(time.time()) - 10000)[0] == 403
        # client append/read/verify + admin rotate, old receipts still verify
        client.append({"event": "frozen", "freeze_id": "F1"})
        assert client.verify() and client.anchor()["seq"] == 2
        assert raw_signed(port, "POST", "/rotate", "admin-1", A_SEED, b"{}")[0] == 200
        assert client.verify()  # pinned includes pre-rotation key
    finally: proc.terminate(); proc.wait(5)
check("audit unauth/role-separation/forged/replay/stale refused; rotate ok", t_audit_auth_roles_replay)

def t_audit_concurrent_seq():
    proc, d, port, client = start_audit()
    try:
        results, errors = [], []
        def w(i):
            try: results.append(client.append({"event": "e", "i": i})["seq"])
            except Exception as e: errors.append(e)
        ts = [threading.Thread(target=w, args=(i,)) for i in range(24)]
        [t.start() for t in ts]; [t.join(20) for t in ts]
        assert not errors, errors
        assert sorted(results) == list(range(1, 25)), sorted(results)
        assert client.verify()
    finally: proc.terminate(); proc.wait(5)
check("audit concurrent writes: seq unique gapless 1..24", t_audit_concurrent_seq)

def t_audit_forged_receipt_and_disconnect():
    # fake server returns forged receipt signature -> client refuses
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); self.rfile.read(n)
            raw = json.dumps({"seq": 1, "prev_hash": "GENESIS",
                "entry_hash": "ab"*32, "signature": "00"*64}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = RemoteAuditClient(f"http://127.0.0.1:{srv.server_address[1]}",
            [ed25519_public_key(W_SEED).hex()], writer_client_id="writer-1",
            writer_seed=W_SEED, allow_plaintext_loopback=True)
        expect_raises(lambda: c.append({"x": 1}), AuditSinkError)
    finally: srv.shutdown()
    # disconnect: dead port -> AuditSinkError (fail closed)
    c2 = RemoteAuditClient(f"http://127.0.0.1:{free_port()}",
        [ed25519_public_key(W_SEED).hex()], writer_client_id="writer-1",
        writer_seed=W_SEED, reader_client_id="reader-1", reader_seed=R_SEED,
        timeout_s=1, allow_plaintext_loopback=True)
    expect_raises(lambda: c2.append({"x": 1}), AuditSinkError)
    assert c2.verify() is False
    # plaintext non-loopback refused client-side; server non-loopback w/o mTLS refused
    expect_raises(lambda: RemoteAuditClient("http://203.0.113.9:9000",
        [ed25519_public_key(W_SEED).hex()]), AuditSinkError)
    expect_raises(lambda: build_server("0.0.0.0", 0, AuditStore(
        tempfile.mkdtemp(dir=TMP), IDENT)), SystemExit)
check("audit forged receipt/disconnect/plaintext-nonloopback refused", t_audit_forged_receipt_and_disconnect)

def t_audit_persistence_failure():
    d = tempfile.mkdtemp(dir=TMP); store = AuditStore(d, IDENT)
    store.append({"event": "ok"}, "writer-1", "n1")
    # make log path a directory -> write fails, no receipt, chain unchanged
    os.rename(store.log_path, store.log_path + ".bak")
    os.makedirs(store.log_path)
    expect_raises(lambda: store.append({"event": "bad"}, "writer-1", "n2"), OSError)
    os.rmdir(store.log_path); os.rename(store.log_path + ".bak", store.log_path)
    assert len(store.entries()) == 1 and store.entries()[0]["seq"] == 1
    r = store.append({"event": "ok2"}, "writer-1", "n3"); assert r["seq"] == 2
check("audit persistence failure: no receipt, chain intact, seq resumes", t_audit_persistence_failure)

def t_hardcap_evidence():
    sent = []
    # production + synthetic evidence refused zero-send
    c, _ = make_caller(make_att(), ok_transport(sent), production=True)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    assert not sent
    # evidence material missing refused (ref+signature alone insufficient)
    c, _ = make_caller(make_att(), ok_transport(sent), ev=b"")
    # empty bytes: hash mismatch path
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    led = Ledger(CFG, "s2", store_path=f"{TMP}/x.json", research_key="SYN-FUND-001",
                 now_fn=lambda: NOW)
    c2 = PerRequestCaller(led, ok_transport(sent), TrustedBudgetConfig(256, 10000, 128),
        hard_cap_attestation=make_att(), trusted_verifiers=VERIFIERS,
        hard_cap_evidence_bytes=None, now_fn=lambda: NOW, production_mode=False)
    expect_raises(lambda: c2("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    # hash mismatch / field mismatch
    c, _ = make_caller(make_att(), ok_transport(sent), ev=evidence_bytes(cap_micro=1))
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    assert not sent
    # cumulative cap refused as single-request proof
    ev = evidence_bytes(cap_kind="cumulative_subkey")
    c, _ = make_caller(make_att(ev, cap_kind="cumulative_subkey"),
                       ok_transport(sent), ev=ev)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    # per-request cap > CNY1 refused
    ev = evidence_bytes(cap_micro=2_000_000)
    c, _ = make_caller(make_att(ev, cap_micro=2_000_000), ok_transport(sent), ev=ev)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    assert not sent
check("hardcap synthetic-prod/missing/hash/cumulative/>1 refused zero-send", t_hardcap_evidence)

def t_hardcap_revocation_expiry():
    sent = []
    reg = {"revoked_attestation_ids": ["ATT-1"], "revoked_evidence_sha256": [],
           "quota_versions": {ACCT: "qv1"}}
    c, _ = make_caller(make_att(), ok_transport(sent), registry=reg)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    reg2 = {"revoked_attestation_ids": [], "revoked_evidence_sha256": [],
            "quota_versions": {ACCT: "qv2-changed"}}
    c, _ = make_caller(make_att(), ok_transport(sent), registry=reg2)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    expired = make_att(issued_at=(NOW - datetime.timedelta(hours=25)).isoformat(),
                       expires_at=(NOW - datetime.timedelta(hours=1)).isoformat())
    c, _ = make_caller(expired, ok_transport(sent))
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    # production without trusted expected / registry refused
    c, _ = make_caller(make_att(), ok_transport(sent), production=True, expected=False)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    assert not sent
check("hardcap revoked/quota-changed/expired/no-trusted-expected refused", t_hardcap_revocation_expiry)

def t_concurrent_gate_reserve():
    # cap 0.5: after first reservation+settle spends, concurrent callers
    # racing gate+reserve cannot both pass when remaining < cap
    store = f"{TMP}/gate-race.json"
    sent = []; lock = threading.Lock()
    def tr(payload):
        with lock: sent.append(payload)
        time.sleep(0.05)
        return {"model": "deepseek-flash",
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10000}}
    # spend ~0.16 first (remaining ~0.84), then race: cap=0.5 passes for
    # first, but reservations+spend push remaining below cap for others
    c0, led0 = make_caller(make_att(), tr, store=store)
    c0("bull", "p", "k", max_output_tokens=10000)
    outcomes = []
    def w():
        c, _ = make_caller(make_att(), tr, store=store)
        try:
            c("bear", "p", "k", max_output_tokens=10000); outcomes.append("ok")
        except Exception as e: outcomes.append(type(e).__name__)
    ts = [threading.Thread(target=w) for _ in range(6)]
    [t.start() for t in ts]; [t.join(30) for t in ts]
    led = Ledger(CFG, "s2", store_path=store, research_key="SYN-FUND-001",
                 now_fn=lambda: NOW)
    assert led.total_spent <= 1.0, led.total_spent
    assert outcomes.count("ok") <= 3, outcomes  # bear role cap 0.2 bounds anyway
    print("  race outcomes", outcomes, "spent", led.total_spent, "sent", len(sent))
check("concurrent hardcap-check+reserve atomic, total<=CNY1", t_concurrent_gate_reserve)

def t_single_overlimit_settlement():
    sent = []
    c, led = make_caller(make_att(), ok_transport(sent, usage=(100, 100000)))
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), BudgetExceeded)
    rec = c.records[-1]; layers = rec["budget_layers"]
    assert layers["provider_per_request_cap_micro"] == 500_000
    assert layers["local_reservation_cny"] < layers["actual_settlement_cny"]
    assert led.total_spent > 0.2  # actual recorded honestly, freeze after
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), Exception)
    assert len(sent) == 1
    # stub-mode success records layer distinction
    sent2 = []; c2, _ = make_caller(make_att(), ok_transport(sent2))
    c2("bull", "p", "k", max_output_tokens=100)
    l2 = c2.records[-1]["budget_layers"]
    assert l2["provider_cumulative_cap"] is None and l2["production_mode"] is False
check("single over-limit: layers distinguished, actual recorded, freeze", t_single_overlimit_settlement)


def t_ratelimit_oversize_mtls():
    from audit_service import RateLimiter
    rl = RateLimiter(limit=3, window=60)
    assert [rl.allow("k") for _ in range(4)] == [True, True, True, False]
    proc, d, port, client = start_audit()
    try:
        body = json.dumps({"event": {"x": "y" * 70000}}).encode()
        assert raw_signed(port, "POST", "/append", "writer-1", W_SEED, body)[0] == 413
    finally: proc.terminate(); proc.wait(5)
    # real mTLS: CA + server cert (SAN 127.0.0.1) + client cert; no-cert refused
    import subprocess as sp
    td = tempfile.mkdtemp(dir=TMP)
    def sh(*a): sp.run(a, cwd=td, check=True, capture_output=True)
    sh("openssl","req","-x509","-newkey","rsa:2048","-keyout","ca.key","-out","ca.crt",
       "-days","2","-nodes","-subj","/CN=test-ca")
    for name, san in (("server", True), ("client", False)):
        sh("openssl","req","-newkey","rsa:2048","-keyout",f"{name}.key","-out",
           f"{name}.csr","-nodes","-subj",f"/CN={name}")
        args=["openssl","x509","-req","-in",f"{name}.csr","-CA","ca.crt","-CAkey",
              "ca.key","-CAcreateserial","-out",f"{name}.crt","-days","2"]
        if san:
            open(os.path.join(td,"san.cnf"),"w").write("subjectAltName=IP:127.0.0.1\n")
            args += ["-extfile","san.cnf"]
        sh(*args)
    d2 = tempfile.mkdtemp(dir=TMP); port2 = free_port()
    idf = os.path.join(d2, "identities.json"); json.dump(IDENT, open(idf, "w"))
    proc2 = subprocess.Popen([sys.executable, os.path.join(CODE, "audit_service.py"),
        d2, str(port2), "--host", "127.0.0.1", "--identities", idf,
        "--tls-cert", f"{td}/server.crt", "--tls-key", f"{td}/server.key",
        "--client-ca", f"{td}/ca.crt"], stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    try:
        time.sleep(1.0)
        pinned = AuditStore(d2, IDENT).pubkeys()["all"]
        c = RemoteAuditClient(f"https://127.0.0.1:{port2}", pinned,
            writer_client_id="writer-1", writer_seed=W_SEED,
            reader_client_id="reader-1", reader_seed=R_SEED,
            ca_file=f"{td}/ca.crt", client_cert=f"{td}/client.crt",
            client_key=f"{td}/client.key")
        c.append({"event": "mtls"}); assert c.verify()
        c_no = RemoteAuditClient(f"https://127.0.0.1:{port2}", pinned,
            writer_client_id="writer-1", writer_seed=W_SEED,
            ca_file=f"{td}/ca.crt")
        expect_raises(lambda: c_no.append({"event": "x"}), AuditSinkError)
    finally: proc2.terminate(); proc2.wait(5)
check("audit rate-limit/oversize + real mTLS ok, no-client-cert refused", t_ratelimit_oversize_mtls)

out = {"total": len(R), "passed": sum(r["pass"] for r in R), "results": R}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
          "test-supplement002-results.json"), "w"), indent=2)
print(f"{out['passed']}/{out['total']} passed")
sys.exit(0 if out["passed"] == out["total"] else 1)
