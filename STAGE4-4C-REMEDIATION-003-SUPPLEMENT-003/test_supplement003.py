"""SUPPLEMENT-003 attack/regression tests. Local stub only, zero real API/fees.
F1 reserved-field overwrite, F2 production trusted config, F3 regression."""
import datetime, hashlib, json, multiprocessing as mp, os, socket, subprocess
import sys, tempfile, threading, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "code"))
from budget_guard import (ed25519_sign, ed25519_public_key, TrustedBudgetConfig,
    TrustedConfigError, RemoteAuditClient, AuditSinkError, FileAuditSink,
    canonical_cap_bytes, HardCapRefused)
from ledger import Ledger, BudgetExceeded
from per_request_caller import PerRequestCaller
from audit_service import AuditStore, RESERVED_EVENT_FIELDS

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
TMP = tempfile.mkdtemp(prefix="supp003-")
CODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code")
W_SEED, R_SEED, A_SEED = bytes([11]*32), bytes([12]*32), bytes([13]*32)
IDENT = {"writer-1": {"role": "writer", "public_key_hex": ed25519_public_key(W_SEED).hex()},
         "reader-1": {"role": "reader", "public_key_hex": ed25519_public_key(R_SEED).hex()},
         "admin-1": {"role": "admin", "public_key_hex": ed25519_public_key(A_SEED).hex()}}

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def start_audit():
    d = tempfile.mkdtemp(dir=TMP); port = free_port()
    idf = os.path.join(d, "identities.json"); json.dump(IDENT, open(idf, "w"))
    proc = subprocess.Popen([sys.executable, os.path.join(CODE, "audit_service.py"),
        d, str(port), "--identities", idf, "--allow-plaintext-loopback"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(50):
        try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.1)
    pinned = AuditStore(d, IDENT).pubkeys()["all"]
    client = RemoteAuditClient(f"http://127.0.0.1:{port}", pinned,
        writer_client_id="writer-1", writer_seed=W_SEED,
        reader_client_id="reader-1", reader_seed=R_SEED,
        allow_plaintext_loopback=True)
    return proc, d, port, client
def raw_signed(port, path, cid, seed, body, nonce):
    ts = str(int(time.time()))
    msg = "|".join(["POST", path, hashlib.sha256(body).hexdigest(), ts, nonce]).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body,
        method="POST", headers={"Content-Type": "application/json",
            "X-Audit-Client": cid, "X-Audit-Timestamp": ts,
            "X-Audit-Nonce": nonce,
            "X-Audit-Signature": ed25519_sign(seed, msg).hex()})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")

# F1: reserved-field overwrite attacks (store, HTTP, client, sink)
def t_reserved_fields():
    d = tempfile.mkdtemp(dir=TMP); store = AuditStore(d, IDENT)
    store.append({"event": "ok"}, "writer-1", "n0")
    for f in sorted(RESERVED_EVENT_FIELDS) + ["_anything", "_"]:
        expect_raises(lambda f=f: store.append(
            {"event": "evil", f: "x"}, "writer-1", f"n-{f}"), PermissionError)
    expect_raises(lambda: store.append("notdict", "writer-1", "nx"), PermissionError)
    expect_raises(lambda: store.append({1: "x"}, "writer-1", "ny"), PermissionError)
    ents = store.entries()
    assert len(ents) == 1 and ents[0]["seq"] == 1, ents  # zero pollution
    # replay protection intact after attacks: same nonce still rejected,
    # and an attack reusing nonce n0 with _nonce override cannot bypass
    expect_raises(lambda: store.append({"event": "replay"}, "writer-1", "n0"),
                  PermissionError)
    expect_raises(lambda: store.append(
        {"event": "evil", "_nonce": "fresh", "_client": "other"},
        "writer-1", "n0"), PermissionError)
    r = store.append({"event": "ok2", "nested": {"seq": 99}}, "writer-1", "n1")
    assert r["seq"] == 2 and r["prev_hash"] == ents[0]["entry_hash"]
    assert r["_client"] == "writer-1" and r["_nonce"] == "n1"
    # FileAuditSink + RemoteAuditClient client-side refusal
    sink = FileAuditSink(os.path.join(d, "sink.jsonl"), b"k" * 32)
    expect_raises(lambda: sink.append({"seq": 5}), AuditSinkError)
    assert sink.entries() == []
check("F1 reserved fields rejected store/sink, chain+replay intact", t_reserved_fields)

def t_reserved_http_and_broken_chain():
    proc, d, port, client = start_audit()
    try:
        client.append({"event": "ok"})
        for f in ("seq", "prev_hash", "entry_hash", "signature", "_client", "_nonce"):
            body = json.dumps({"event": {"event": "evil", f: "x"}}).encode()
            code, _ = raw_signed(port, "/append", "writer-1", W_SEED, body,
                                 os.urandom(8).hex())
            assert code == 403, (f, code)
        expect_raises(lambda: client.append({"seq": 1}), AuditSinkError)
        assert client.verify() and len(client.entries()) == 1
    finally: proc.terminate(); proc.wait(5)
    # broken existing chain: append refused, no extension
    d2 = tempfile.mkdtemp(dir=TMP); store = AuditStore(d2, IDENT)
    store.append({"event": "a"}, "writer-1", "b1")
    lines = open(store.log_path).read().splitlines()
    e = json.loads(lines[0]); e["seq"] = 7
    open(store.log_path, "w").write(json.dumps(e) + "\n")
    expect_raises(lambda: store.append({"event": "b"}, "writer-1", "b2"),
                  PermissionError)
    assert len(store.entries()) == 1
check("F1 reserved fields HTTP 403 zero pollution; broken chain refuses", t_reserved_http_and_broken_chain)

def _mp_append(d, nonce, q):
    sys.path.insert(0, CODE)
    from audit_service import AuditStore as AS
    try:
        r = AS(d, IDENT).append({"event": "mp"}, "writer-1", nonce)
        q.put(("ok", r["seq"]))
    except Exception as e: q.put(("err", type(e).__name__))
def _mp_nonce(d, q):
    sys.path.insert(0, CODE)
    from audit_service import AuditStore as AS
    try:
        AS(d, IDENT).check_and_record_nonce("reader-1", "shared-nonce")
        q.put("ok")
    except Exception as e: q.put(type(e).__name__)

def t_cross_process():
    d = tempfile.mkdtemp(dir=TMP); AuditStore(d, IDENT)
    # 8 processes, distinct nonces: seq 1..8 unique gapless
    ctx = mp.get_context("fork"); q = ctx.Queue()
    ps = [ctx.Process(target=_mp_append, args=(d, f"mp-{i}", q)) for i in range(8)]
    [p.start() for p in ps]; [p.join(20) for p in ps]
    res = [q.get() for _ in range(8)]
    assert sorted(v for k, v in res if k == "ok") == list(range(1, 9)), res
    ents = AuditStore(d, IDENT).entries()
    assert [e["seq"] for e in ents] == list(range(1, 9))
    assert all(ents[i]["prev_hash"] == ents[i-1]["entry_hash"] for i in range(1, 8))
    # 6 processes racing SAME append nonce: exactly 1 succeeds
    q2 = ctx.Queue()
    ps = [ctx.Process(target=_mp_append, args=(d, "same-nonce", q2)) for _ in range(6)]
    [p.start() for p in ps]; [p.join(20) for p in ps]
    res2 = [q2.get() for _ in range(6)]
    assert [k for k, _ in res2].count("ok") == 1, res2
    # 6 processes racing same non-append nonce: exactly 1 succeeds
    q3 = ctx.Queue()
    ps = [ctx.Process(target=_mp_nonce, args=(d, q3)) for _ in range(6)]
    [p.start() for p in ps]; [p.join(20) for p in ps]
    res3 = [q3.get() for _ in range(6)]
    assert res3.count("ok") == 1, res3
check("F3 cross-process append seq/nonce races exactly-once", t_cross_process)

def t_rotation_history():
    proc, d, port, client = start_audit()
    try:
        client.append({"event": "pre-rotate"})
        # admin rotates via signed raw request
        body = b"{}"; ts = str(int(time.time())); nonce = os.urandom(8).hex()
        msg = "|".join(["POST", "/rotate", hashlib.sha256(body).hexdigest(),
                        ts, nonce]).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/rotate", data=body,
            method="POST", headers={"Content-Type": "application/json",
                "X-Audit-Client": "admin-1", "X-Audit-Timestamp": ts,
                "X-Audit-Nonce": nonce,
                "X-Audit-Signature": ed25519_sign(A_SEED, msg).hex()})
        with urllib.request.urlopen(req, timeout=5) as r:
            keys = json.loads(r.read())
        # client pinned only old key: pre-rotate receipt still verifies,
        # post-rotate append receipt (new key) refused until re-pin
        assert client.verify()
        expect_raises(lambda: client.append({"event": "post"}), AuditSinkError)
        client2 = RemoteAuditClient(f"http://127.0.0.1:{port}", keys["all"],
            writer_client_id="writer-1", writer_seed=W_SEED,
            reader_client_id="reader-1", reader_seed=R_SEED,
            allow_plaintext_loopback=True)
        client2.append({"event": "post-rotate"})
        assert client2.verify() and len(client2.entries()) == 3
    finally: proc.terminate(); proc.wait(5)
check("F3 rotation: history receipts verify, re-pin required", t_rotation_history)

# F2: production trusted config
ACCT = hashlib.sha256(b"acct").hexdigest(); SUB = hashlib.sha256(b"subkey").hexdigest()
VER_SEED = bytes([7] * 32)
VERIFIERS = {"verifier-1": ed25519_public_key(VER_SEED).hex()}
def evidence_bytes():
    return json.dumps({"provider": "deepseek", "account_id_hash": ACCT,
        "subkey_id_hash": SUB, "cap_micro": 500_000, "cap_kind": "per_request",
        "currency": "CNY", "quota_version": "qv1",
        "evidence_source_type": "synthetic_test"}, sort_keys=True).encode()
def make_att():
    ev = evidence_bytes()
    att = {"attestation_id": "ATT-1", "provider": "deepseek",
           "account_id_hash": ACCT, "subkey_id_hash": SUB, "cap_micro": 500_000,
           "cap_kind": "per_request", "currency": "CNY",
           "scope_research_key": "syn-fund-001", "scope_model": "deepseek-flash",
           "evidence_ref": "evidence://q1",
           "evidence_sha256": hashlib.sha256(ev).hexdigest(),
           "evidence_source_type": "synthetic_test",
           "verification_method": "synthetic_test", "quota_version": "qv1",
           "verifier_id": "verifier-1",
           "issued_at": (NOW - datetime.timedelta(hours=1)).isoformat(),
           "expires_at": (NOW + datetime.timedelta(hours=12)).isoformat(),
           "nonce": "n1"}
    att["verifier_signature"] = ed25519_sign(VER_SEED, canonical_cap_bytes(att)).hex()
    return att
def ledger():
    return Ledger(CFG, "s3", store_path=f"{TMP}/led-{os.urandom(4).hex()}.json",
                  research_key="SYN-FUND-001", now_fn=lambda: NOW)
def transport(sent):
    def tr(payload):
        sent.append(payload)
        return {"model": "deepseek-flash",
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50}}
    return tr
def write_cfg(overhead=256):
    p = f"{TMP}/cfg-{os.urandom(4).hex()}.json"
    raw = json.dumps({"template_overhead_tokens": overhead,
        "max_input_token_bound": 10000,
        "provider_hidden_prompt_allowance_tokens": 128}).encode()
    open(p, "wb").write(raw)
    return p, hashlib.sha256(raw).hexdigest()
def prod_kw():
    return dict(hard_cap_attestation=make_att(), trusted_verifiers=VERIFIERS,
        hard_cap_evidence_bytes=evidence_bytes(), now_fn=lambda: NOW,
        expected_provider="deepseek", expected_account_id_hash=ACCT,
        expected_subkey_id_hash=SUB,
        revocation_registry={"revoked_attestation_ids": [],
            "revoked_evidence_sha256": [], "quota_versions": {ACCT: "qv1"}})

def t_production_config_gate():
    sent = []
    # direct test config in production refused at construction, zero send
    expect_raises(lambda: PerRequestCaller(ledger(), transport(sent),
        TrustedBudgetConfig(256, 10000, 128), production_mode=True, **prod_kw()),
        TrustedConfigError)
    # direct trusted=True construction refused
    expect_raises(lambda: TrustedBudgetConfig(256, trusted=True), TrustedConfigError)
    # wrong type / missing / dict / subclass refused
    class Sub(TrustedBudgetConfig): pass
    for bad in (None, {"template_overhead_tokens": 256}, "cfg", Sub(256)):
        expect_raises(lambda bad=bad: PerRequestCaller(ledger(), transport(sent),
            bad, production_mode=True, **prod_kw()), TrustedConfigError)
        expect_raises(lambda bad=bad: PerRequestCaller(ledger(), transport(sent),
            bad, production_mode=False, **prod_kw()), TrustedConfigError)
    # non-bool production_mode refused (no truthy bypass)
    p, pin = write_cfg()
    cfg = TrustedBudgetConfig.from_protected_file(p, pin)
    for bad_mode in (1, "true", None):
        expect_raises(lambda m=bad_mode: PerRequestCaller(ledger(),
            transport(sent), cfg, production_mode=m, **prod_kw()),
            TrustedConfigError)
    assert not sent
    # valid production config constructs; synthetic evidence still refused
    c = PerRequestCaller(ledger(), transport(sent), cfg,
                         production_mode=True, **prod_kw())
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    assert not sent
    # immutability: mode/config cannot be flipped
    expect_raises(lambda: setattr(c, "production_mode", False), TrustedConfigError)
    expect_raises(lambda: setattr(c, "trusted_config",
                                  TrustedBudgetConfig(1)), TrustedConfigError)
    expect_raises(lambda: setattr(cfg, "template_overhead_tokens", 0),
                  TrustedConfigError)
check("F2 production gate: test/wrong/missing config zero-send", t_production_config_gate)

def t_config_file_attacks():
    sent = []
    p, pin = write_cfg()
    # wrong pinned hash / missing file / missing pin refused
    expect_raises(lambda: TrustedBudgetConfig.from_protected_file(p, "0" * 64),
                  TrustedConfigError)
    expect_raises(lambda: TrustedBudgetConfig.from_protected_file(
        f"{TMP}/nope.json", pin), TrustedConfigError)
    expect_raises(lambda: TrustedBudgetConfig.from_protected_file(p, None),
                  TrustedConfigError)
    expect_raises(lambda: PerRequestCaller.for_production(
        ledger(), transport(sent), p, "0" * 64, **prod_kw()), TrustedConfigError)
    # for_production override attempts refused
    expect_raises(lambda: PerRequestCaller.for_production(
        ledger(), transport(sent), p, pin, production_mode=False, **prod_kw()),
        TrustedConfigError)
    c = PerRequestCaller.for_production(ledger(), transport(sent), p, pin,
                                        **prod_kw())
    assert c.production_mode is True
    # file replaced after load: per-send recheck refuses, zero send
    raw2 = json.dumps({"template_overhead_tokens": 0,
        "max_input_token_bound": 10000,
        "provider_hidden_prompt_allowance_tokens": 128}).encode()
    open(p, "wb").write(raw2)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100),
                  TrustedConfigError)
    assert not sent
    # file deleted after load also refused
    p2, pin2 = write_cfg()
    c2 = PerRequestCaller.for_production(ledger(), transport(sent), p2, pin2,
                                         **prod_kw())
    os.remove(p2)
    expect_raises(lambda: c2("bull", "p", "k", max_output_tokens=100),
                  TrustedConfigError)
    assert not sent
check("F2 config hash/replacement/deletion attacks zero-send", t_config_file_attacks)

def t_test_mode_isolation_and_concurrent_budget():
    sent = []
    # test mode with direct config works (stub), cannot flip to production
    c = PerRequestCaller(ledger(), transport(sent),
        TrustedBudgetConfig(256, 10000, 128), production_mode=False, **prod_kw())
    c("bull", "p", "k", max_output_tokens=100); assert len(sent) == 1
    expect_raises(lambda: setattr(c, "production_mode", True), TrustedConfigError)
    # concurrent budget check+reserve regression (shared store, cap binds)
    store = f"{TMP}/race-{os.urandom(4).hex()}.json"; sent2 = []
    lock = threading.Lock()
    def tr(payload):
        with lock: sent2.append(payload)
        time.sleep(0.03)
        return {"model": "deepseek-flash",
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10000}}
    def mk():
        led = Ledger(CFG, "s3", store_path=store, research_key="SYN-FUND-001",
                     now_fn=lambda: NOW)
        return PerRequestCaller(led, tr, TrustedBudgetConfig(256, 10000, 128),
                                production_mode=False, **prod_kw())
    mk()("bull", "p", "k", max_output_tokens=10000)
    outcomes = []
    def w():
        try: mk()("bear", "p", "k", max_output_tokens=10000); outcomes.append("ok")
        except Exception as e: outcomes.append(type(e).__name__)
    ts = [threading.Thread(target=w) for _ in range(6)]
    [t.start() for t in ts]; [t.join(30) for t in ts]
    led = Ledger(CFG, "s3", store_path=store, research_key="SYN-FUND-001",
                 now_fn=lambda: NOW)
    assert led.total_spent <= 1.0, led.total_spent
    print("  race outcomes", outcomes, "spent", led.total_spent)
check("F2/F3 test isolation + concurrent budget regression", t_test_mode_isolation_and_concurrent_budget)

out = {"total": len(R), "passed": sum(r["pass"] for r in R), "results": R}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
          "test-supplement003-results.json"), "w"), indent=2)
print(f"{out['passed']}/{out['total']} passed")
sys.exit(0 if out["passed"] == out["total"] else 1)
