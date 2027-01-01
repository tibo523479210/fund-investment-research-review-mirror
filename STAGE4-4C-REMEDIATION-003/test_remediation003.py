"""003 local stub/attack tests. Zero real API, zero fees."""
import datetime, hashlib, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "code"))
from budget_guard import (ed25519_sign, ed25519_verify, ed25519_public_key,
    TrustedBudgetConfig, TrustedConfigError, RemoteAuditClient,
    FileAuditSink, canonical_auth_bytes, canonical_cap_bytes, HardCapRefused)
from ledger import Ledger, BudgetExceeded
from per_request_caller import PerRequestCaller

R = []
def check(name, fn):
    try:
        fn(); R.append((name, True, "")); print("PASS", name)
    except Exception as e:
        R.append((name, False, repr(e))); print("FAIL", name, repr(e))
def expect_raises(fn, exc=Exception):
    try: fn()
    except exc: return
    raise AssertionError("expected raise")

NOW = datetime.datetime(2027, 1, 2, 3, 0, tzinfo=datetime.timezone.utc)
CFG = {"budget_cny": {"total_per_run": 1.0,
        "roles": {"bull": .2, "bear": .2, "rebuttal": .2, "audit": .15,
                  "risk": .1, "chair": .15},
        "reservation_ttl_seconds": 3600},
       "pricing_cny_per_million_tokens": {"input_offpeak": 1.0,
        "output_offpeak": 4.0, "peak_multiplier": 2.0,
        "verified_at": "2027-01-01", "valid_days": 90},
       "model": {"provider_ref": "deepseek"}}
TMP = tempfile.mkdtemp(prefix="rem003-")

# F1 RFC8032 vectors
def t_rfc():
    v = [("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
          "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", b"",
          "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
          "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
         ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
          "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
          bytes([0x72]),
          "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69d"
          "a085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")]
    for sk, pk, msg, sig in v:
        assert ed25519_public_key(bytes.fromhex(sk)).hex() == pk
        assert ed25519_sign(bytes.fromhex(sk), msg).hex() == sig
        assert ed25519_verify(bytes.fromhex(pk), msg, bytes.fromhex(sig))
check("F1 RFC8032 test vectors via libsodium", t_rfc)

def t_cross_openssl():
    seed = bytes(range(32)); msg = b"cross-implementation 003"
    pk, sig = ed25519_public_key(seed), ed25519_sign(seed, msg)
    # DER wrap raw pk: 302a300506032b6570032100 || pk
    der = bytes.fromhex("302a300506032b6570032100") + pk
    open(f"{TMP}/pk.der", "wb").write(der)
    open(f"{TMP}/msg", "wb").write(msg); open(f"{TMP}/sig", "wb").write(sig)
    subprocess.run(["openssl", "pkey", "-pubin", "-inform", "DER",
                    "-in", f"{TMP}/pk.der", "-out", f"{TMP}/pk.pem"], check=True)
    r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin",
                        "-inkey", f"{TMP}/pk.pem", "-rawin",
                        "-in", f"{TMP}/msg", "-sigfile", f"{TMP}/sig"],
                       capture_output=True)
    assert r.returncode == 0, r.stderr  # libsodium sig verified by OpenSSL
    # OpenSSL sign -> libsodium verify (PKCS8 DER: 302e020100300506032b657004220420||seed)
    der_sk = bytes.fromhex("302e020100300506032b657004220420") + seed
    open(f"{TMP}/sk.der", "wb").write(der_sk)
    subprocess.run(["openssl", "pkey", "-inform", "DER", "-in", f"{TMP}/sk.der",
                    "-out", f"{TMP}/sk.pem"], check=True)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", f"{TMP}/sk.pem",
                    "-rawin", "-in", f"{TMP}/msg", "-out", f"{TMP}/sig2"], check=True)
    assert ed25519_verify(pk, msg, open(f"{TMP}/sig2", "rb").read())
check("F1 cross-implementation libsodium<->OpenSSL", t_cross_openssl)

def t_bad_sig():
    seed = os.urandom(32); pk = ed25519_public_key(seed)
    sig = ed25519_sign(seed, b"m")
    assert not ed25519_verify(ed25519_public_key(os.urandom(32)), b"m", sig)
    bad = bytearray(sig); bad[0] ^= 1
    assert not ed25519_verify(pk, b"m", bytes(bad))
    assert not ed25519_verify(pk, b"m", sig[:63])      # illegal length
    assert not ed25519_verify(pk[:31], b"m", sig)      # illegal pk length
    assert not ed25519_verify(pk, b"m", b"\xff" * 64)  # illegal encoding
check("F1 wrong key/sig/illegal encoding rejected", t_bad_sig)

# F3 trusted config
def t_trusted():
    p = f"{TMP}/trusted.json"
    raw = json.dumps({"template_overhead_tokens": 256,
                      "max_input_token_bound": 10000,
                      "provider_hidden_prompt_allowance_tokens": 128}).encode()
    open(p, "wb").write(raw)
    cfg = TrustedBudgetConfig.from_protected_file(
        p, hashlib.sha256(raw).hexdigest())
    assert cfg.trusted and cfg.template_overhead_tokens == 256
    expect_raises(lambda: TrustedBudgetConfig.from_protected_file(p, "0" * 64),
                  TrustedConfigError)  # tampered/pinned mismatch
    expect_raises(lambda: setattr(cfg, "template_overhead_tokens", 0),
                  TrustedConfigError)  # immutable
check("F3 hash-pinned trusted config, immutable", t_trusted)

# helpers for caller/hard-cap
VER_SEED = bytes([7] * 32)
VERIFIERS = {"verifier-1": ed25519_public_key(VER_SEED).hex()}
EVIDENCE = b"provider quota screenshot/export bytes (test)"
def make_att(**over):
    att = {"attestation_id": "ATT-1", "provider": "deepseek",
           "account_id_hash": hashlib.sha256(b"acct").hexdigest(),
           "subkey_id_hash": hashlib.sha256(b"subkey").hexdigest(),
           "cap_micro": 500_000, "currency": "CNY",
           "scope_research_key": "syn-fund-001", "scope_model": "deepseek-flash",
           "evidence_ref": "evidence://quota-1",
           "evidence_sha256": hashlib.sha256(EVIDENCE).hexdigest(),
           "verifier_id": "verifier-1",
           "issued_at": (NOW - datetime.timedelta(hours=1)).isoformat(),
           "expires_at": (NOW + datetime.timedelta(hours=12)).isoformat(),
           "nonce": "n1"}
    att.update(over)
    att["verifier_signature"] = ed25519_sign(
        VER_SEED, canonical_cap_bytes(att)).hex()
    return att
def make_caller(att, transport=None, verifiers=VERIFIERS, evidence=EVIDENCE):
    led = Ledger(CFG, "run003", store_path=f"{TMP}/led-{os.urandom(4).hex()}.json",
                 research_key="SYN-FUND-001", now_fn=lambda: NOW)
    sent = []
    def tr(payload):
        sent.append(payload)
        return {"model": "deepseek-flash",
                "choices": [{"message": {"content": "{}"},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50}}
    caller = PerRequestCaller(
        led, transport or tr,
        TrustedBudgetConfig(256, 10000, 128),
        hard_cap_attestation=att, trusted_verifiers=verifiers,
        hard_cap_evidence_bytes=evidence, now_fn=lambda: NOW)
    return caller, sent

def t_cap_ok_and_forgeries():
    c, sent = make_caller(make_att())
    out = c("bull", "prompt", "pkg", max_output_tokens=100)
    assert len(sent) == 1 and c.records[0]["reserved_text_sha256"] == \
        c.records[0]["payload_text_sha256"]
    # forged: caller self-signs with own key, claims verifier-1
    att = make_att()
    att["verifier_signature"] = ed25519_sign(
        os.urandom(32), canonical_cap_bytes(att)).hex()
    c, sent = make_caller(att)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10), HardCapRefused)
    assert not sent
    # tamper cap but keep signature
    att = make_att(); att["cap_micro"] = 999_999
    c, sent = make_caller(att)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10), HardCapRefused)
    assert not sent
    # unsigned dict (002-style) refused
    c, sent = make_caller({"type": "subkey_quota", "cap_micro": 1,
                           "evidence_ref": "x",
                           "verified_at": NOW.isoformat()})
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10), HardCapRefused)
    assert not sent
    # no attestation refused
    c, sent = make_caller(None)
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10), HardCapRefused)
    assert not sent
check("F4 signed cap ok; forged/tampered/unsigned/none refused zero-send",
      t_cap_ok_and_forgeries)

def t_cap_scope_expiry_evidence():
    cases = [make_att(scope_research_key="other"),
             make_att(scope_model="deepseek-pro"),
             make_att(currency="USD"),
             make_att(expires_at=(NOW - datetime.timedelta(hours=1)).isoformat(),
                      issued_at=(NOW - datetime.timedelta(hours=2)).isoformat()),
             make_att(cap_micro=2_000_000)]  # cap > remaining 1 CNY
    for att in cases:
        c, sent = make_caller(att)
        expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10),
                      HardCapRefused)
        assert not sent
    c, sent = make_caller(make_att(), evidence=b"different evidence")
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10), HardCapRefused)
    assert not sent
    c, sent = make_caller(make_att(verifier_id="unknown-verifier"))
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=10), HardCapRefused)
    assert not sent
check("F4 scope/currency/expiry/cap>remaining/evidence/verifier refused",
      t_cap_scope_expiry_evidence)

def t_caller_overhead_forbidden():
    led = Ledger(CFG, "r", store_path=f"{TMP}/led-x.json",
                 research_key="SYN-FUND-001", now_fn=lambda: NOW)
    expect_raises(lambda: PerRequestCaller(
        led, lambda p: None, TrustedBudgetConfig(256),
        template_overhead_tokens=0), TypeError)
    expect_raises(lambda: PerRequestCaller(
        led, lambda p: None, TrustedBudgetConfig(256),
        provider_hard_cap={"cap_micro": 1}), TypeError)
check("F3/F4 caller-declared overhead/cap parameters forbidden",
      t_caller_overhead_forbidden)

# F2 remote audit service (separate process)
PORT = 18741
DATA = f"{TMP}/audit-data"
def start_service():
    p = subprocess.Popen([sys.executable,
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "code", "audit_service.py"), DATA, str(PORT)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/pubkeys", timeout=1)
            return p
        except Exception: time.sleep(0.1)
    raise RuntimeError("audit service did not start")
svc = start_service()
PUB = json.loads(urllib.request.urlopen(
    f"http://127.0.0.1:{PORT}/pubkeys").read())

AUTH_SEED, REV_SEED = bytes([1] * 32), bytes([2] * 32)
IDENT = {"alice": {"role": "authorizer",
                   "public_key_hex": ed25519_public_key(AUTH_SEED).hex()},
         "bob": {"role": "reviewer",
                 "public_key_hex": ed25519_public_key(REV_SEED).hex()},
         "exec-1": {"role": "executor", "public_key_hex": "00" * 32}}
def frozen_ledger(sink, allow_test=False, name=None):
    led = Ledger(CFG, "run003", store_path=f"{TMP}/led-{name or os.urandom(4).hex()}.json",
                 research_key="SYN-FUND-001", now_fn=lambda: NOW,
                 trusted_identities=IDENT, executor_id="exec-1",
                 audit_sink=sink, allow_test_audit_sink=allow_test)
    rid = led.reserve("audit", 100, 100, peak=True)
    try:
        led.settle(rid, "audit", model="deepseek-flash", input_tokens=100,
                   output_tokens=100000, finish_reason="stop", peak=True)
    except BudgetExceeded: pass
    assert led.summary()["budget_frozen"]
    return led
def make_auth(led):
    frz = led.summary()["budget_frozen"]
    auth = {"authorization_id": "AUTH-" + os.urandom(4).hex(),
            "authorizer_id": "alice", "reviewer_id": "bob",
            "executor_id": "exec-1", "scope": "budget_unfreeze",
            "research_key": "SYN-FUND-001", "freeze_id": frz["freeze_id"],
            "reason": "reviewed", "issued_at": NOW.isoformat(),
            "expires_at": (NOW + datetime.timedelta(days=1)).isoformat(),
            "nonce": os.urandom(8).hex()}
    auth["authorizer_signature"] = ed25519_sign(
        AUTH_SEED, canonical_auth_bytes(auth)).hex()
    auth["reviewer_signature"] = ed25519_sign(
        REV_SEED, canonical_auth_bytes(auth)).hex()
    return auth

def t_remote_unfreeze():
    client = RemoteAuditClient(f"http://127.0.0.1:{PORT}", PUB["all"])
    led = frozen_ledger(client)
    assert led.verify_external_audit()
    spent = led.total_spent
    led.unfreeze_budget(make_auth(led))
    assert not led.summary()["budget_frozen"] and led.total_spent == spent
    assert led.verify_external_audit()
check("F2 remote audit freeze/unfreeze, spent not reset", t_remote_unfreeze)

def t_file_sink_not_production():
    sink = FileAuditSink(f"{TMP}/file-audit.jsonl", os.urandom(32))
    led = frozen_ledger(sink)  # allow_test=False
    expect_raises(lambda: led.unfreeze_budget(make_auth(led)), BudgetExceeded)
    assert led.summary()["budget_frozen"]
check("F2 FileAuditSink refused for production unfreeze",
      t_file_sink_not_production)

def t_worm_no_delete():
    for method in ("DELETE", "PUT", "PATCH"):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/entries",
                                     method=method)
        try:
            urllib.request.urlopen(req, timeout=2); raise AssertionError(method)
        except urllib.error.HTTPError as e:
            assert e.code == 405
check("F2 WORM interface: update/delete 405", t_worm_no_delete)

def t_tail_truncation_refused():
    client = RemoteAuditClient(f"http://127.0.0.1:{PORT}", PUB["all"])
    led = frozen_ledger(client)
    # simulate tail loss on service storage, restart service
    global svc
    svc.terminate(); svc.wait()
    lines = open(f"{DATA}/audit.log.jsonl").read().strip().split("\n")
    open(f"{DATA}/audit.log.jsonl", "w").write("\n".join(lines[:-1]) + "\n")
    svc = start_service()
    expect_raises(lambda: led.unfreeze_budget(make_auth(led)), BudgetExceeded)
    assert led.summary()["budget_frozen"]
check("F2 audit tail truncation => unfreeze refused", t_tail_truncation_refused)

def t_rotation_and_recovery():
    # fresh data dir service on another port for clean rotation test
    global PORT, DATA, svc
    svc.terminate(); svc.wait()
    PORT, DATA = 18742, f"{TMP}/audit-data2"
    svc = start_service()
    pub = json.loads(urllib.request.urlopen(
        f"http://127.0.0.1:{PORT}/pubkeys").read())
    client = RemoteAuditClient(f"http://127.0.0.1:{PORT}", pub["all"])
    led = frozen_ledger(client)
    anchor_before = client.anchor()
    # recovery: restart, anchor unchanged, unfreeze still works later
    svc.terminate(); svc.wait(); svc = start_service()
    client2 = RemoteAuditClient(f"http://127.0.0.1:{PORT}", pub["all"])
    assert client2.anchor() == anchor_before and client2.verify()
    # rotation (admin token read from service data dir = service-side only)
    keys = json.load(open(f"{DATA}/keys.json"))
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/rotate",
        data=json.dumps({"admin_token_hex": keys["admin_token_hex"]}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    newpub = json.loads(urllib.request.urlopen(req).read())
    assert newpub["current"] != pub["current"] and pub["current"] in newpub["all"]
    # bad admin token refused
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/rotate",
        data=json.dumps({"admin_token_hex": "00" * 32}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req); raise AssertionError("rotate forged")
    except urllib.error.HTTPError as e: assert e.code == 403
    # client pinning old+new verifies old entries + new appends; unfreeze ok
    client3 = RemoteAuditClient(f"http://127.0.0.1:{PORT}", newpub["all"])
    led.audit_sink = client3
    assert led.verify_external_audit()
    led.unfreeze_budget(make_auth(led))
    assert led.verify_external_audit()
check("F2 key rotation + restart recovery, old receipts verify",
      t_rotation_and_recovery)

def t_audit_unavailable_refused():
    pub = json.loads(urllib.request.urlopen(
        f"http://127.0.0.1:{PORT}/pubkeys").read())
    client = RemoteAuditClient(f"http://127.0.0.1:{PORT}", pub["all"])
    led = frozen_ledger(client)
    global svc
    svc.terminate(); svc.wait()
    expect_raises(lambda: led.unfreeze_budget(make_auth(led)), BudgetExceeded)
    assert led.summary()["budget_frozen"]
check("F2 audit unavailable => unfreeze refused (fail closed)",
      t_audit_unavailable_refused)

passed = sum(1 for _, ok, _ in R if ok)
print(f"\n{passed}/{len(R)} passed")
json.dump({"passed": passed, "total": len(R),
           "results": [{"name": n, "ok": ok, "error": e} for n, ok, e in R]},
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "test-results.json"), "w"), indent=2)
sys.exit(0 if passed == len(R) else 1)
