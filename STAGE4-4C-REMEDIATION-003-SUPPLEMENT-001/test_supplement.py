"""REMEDIATION-003 supplement F5: concurrency/crash/over-usage/repeat-evidence.
Local stub only. Zero real API, zero fees."""
import datetime, hashlib, json, multiprocessing as mp, os, subprocess, sys
import tempfile, threading, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "code"))
from budget_guard import (ed25519_sign, ed25519_public_key, TrustedBudgetConfig,
    RemoteAuditClient, canonical_auth_bytes, canonical_cap_bytes, HardCapRefused)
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
TMP = tempfile.mkdtemp(prefix="rem003supp-")
CODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code")

VER_SEED = bytes([7] * 32)
VERIFIERS = {"verifier-1": ed25519_public_key(VER_SEED).hex()}
EVIDENCE = b"provider quota export bytes (test)"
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
    att["verifier_signature"] = ed25519_sign(VER_SEED, canonical_cap_bytes(att)).hex()
    return att
def make_caller(att, transport, store=None):
    led = Ledger(CFG, "supp", store_path=store or f"{TMP}/led-{os.urandom(4).hex()}.json",
                 research_key="SYN-FUND-001", now_fn=lambda: NOW)
    return PerRequestCaller(led, transport, TrustedBudgetConfig(256, 10000, 128),
        hard_cap_attestation=att, trusted_verifiers=VERIFIERS,
        hard_cap_evidence_bytes=EVIDENCE, now_fn=lambda: NOW), led
def ok_transport(sent, usage=(100, 50)):
    def tr(payload):
        sent.append(payload)
        return {"model": "deepseek-flash",
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
    return tr

# 1 provider usage exceeds max_tokens: cost recorded, freeze, next zero-send
def t_over_usage():
    sent = []
    c, led = make_caller(make_att(), ok_transport(sent, usage=(100, 100000)))
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), BudgetExceeded)
    assert len(sent) == 1                       # the over-usage send happened
    assert led.total_spent > 0.2                # actual cost recorded, not hidden
    assert led.summary()["budget_frozen"]        # frozen after over-reservation
    expect_raises(lambda: c("bull", "p", "k", max_output_tokens=100), Exception)
    assert len(sent) == 1, "frozen: zero further sends"
check("F5 provider usage>max_tokens recorded+freeze+next zero-send", t_over_usage)

# 2 repeat evidence: same attestation reusable only while valid & cap<=remaining;
#   after spend shrinks remaining below cap, replay refused zero-send; expired refused
def t_repeat_evidence():
    sent = []
    c, led = make_caller(make_att(cap_micro=900_000), ok_transport(sent, usage=(100, 10000)))
    c("bull", "p", "k", max_output_tokens=10000)
    c("bull", "p", "k", max_output_tokens=10000)  # spent ~0.16, remaining <0.9
    assert len(sent) == 2
    expect_raises(lambda: c("bear", "p", "k", max_output_tokens=100), HardCapRefused)
    assert len(sent) == 2, "stale-cap replay zero-send"
    sent2 = []
    expired = make_att(issued_at=(NOW - datetime.timedelta(hours=25)).isoformat(),
                       expires_at=(NOW - datetime.timedelta(hours=1)).isoformat())
    c2, _ = make_caller(expired, ok_transport(sent2))
    expect_raises(lambda: c2("bull", "p", "k", max_output_tokens=100), HardCapRefused)
    assert not sent2
check("F5 repeat/expired evidence refused when cap>remaining or expired", t_repeat_evidence)

# 3 concurrent budget race (processes): reservations never exceed role limit
def _reserve_worker(store, q):
    sys.path.insert(0, CODE)
    from ledger import Ledger as L, BudgetExceeded as BE
    led = L(CFG, "race", store_path=store, research_key="SYN-FUND-001",
            now_fn=lambda: NOW)
    ok = 0
    for _ in range(10):
        try:
            led.reserve("bull", 1000, 10000, peak=True)  # 0.082 CNY each, limit 0.2
            ok += 1
        except BE:
            pass
    q.put(ok)
def t_concurrent_reserve():
    store = f"{TMP}/race.json"
    Ledger(CFG, "race", store_path=store, research_key="SYN-FUND-001", now_fn=lambda: NOW)
    ctx = mp.get_context("fork"); q = ctx.Queue()
    procs = [ctx.Process(target=_reserve_worker, args=(store, q)) for _ in range(8)]
    [p.start() for p in procs]; [p.join(30) for p in procs]
    assert all(p.exitcode == 0 for p in procs)
    total_ok = sum(q.get() for _ in procs)
    led = Ledger(CFG, "race", store_path=store, research_key="SYN-FUND-001", now_fn=lambda: NOW)
    reserved = sum(r["amount_micro"] for r in led.reservations.values()
                   if r["status"] in ("active", "orphaned", "held"))
    assert total_ok == 2, total_ok               # 2*0.082<=0.2<3*0.082
    assert reserved <= 200_000, reserved
check("F5 concurrent process reservations capped at role limit (8 procs x10)",
      t_concurrent_reserve)

# 4 crash after reserve: orphaned reservation still occupies; TTL sweep frees
def t_crash_reserve():
    store = f"{TMP}/crash.json"
    child = subprocess.run([sys.executable, "-c", f"""
import sys, datetime; sys.path.insert(0, {CODE!r})
from ledger import Ledger
cfg = {CFG!r}
now = datetime.datetime(2027,1,2,3,0,tzinfo=datetime.timezone.utc)
led = Ledger(cfg, "crash", store_path={store!r}, research_key="SYN-FUND-001", now_fn=lambda: now)
led.reserve("bull", 1000, 10000, peak=True)
import os; os._exit(3)  # hard crash, no settle/release
"""], capture_output=True)
    assert child.returncode == 3
    led = Ledger(CFG, "after", store_path=store, research_key="SYN-FUND-001",
                 now_fn=lambda: NOW)
    res = list(led.reservations.values())
    assert len(res) == 1 and res[0]["status"] == "orphaned", res
    assert led.remaining("bull") < 0.2           # still occupying, not dropped
    freed = led.sweep_expired_reservations(
        now=NOW + datetime.timedelta(seconds=7200))
    # created_at is real clock; sweep far future frees orphaned only
    freed = freed or led.sweep_expired_reservations(
        now=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=7200))
    assert len(freed) == 1 and led.remaining("bull") == 0.2
check("F5 crash after reserve: orphaned occupies, TTL sweep recovers", t_crash_reserve)

# 5 crash during transport (after send, usage unknown): reservation not lost
def t_crash_transport():
    store = f"{TMP}/crash2.json"
    att = make_att()
    child = subprocess.run([sys.executable, "-c", f"""
import sys, datetime, os; sys.path.insert(0, {CODE!r})
from ledger import Ledger
from budget_guard import TrustedBudgetConfig, ed25519_public_key
from per_request_caller import PerRequestCaller
cfg = {CFG!r}; now = datetime.datetime(2027,1,2,3,0,tzinfo=datetime.timezone.utc)
led = Ledger(cfg, "crash", store_path={store!r}, research_key="SYN-FUND-001", now_fn=lambda: now)
def tr(payload): os._exit(4)  # crash mid-request, usage unknown
c = PerRequestCaller(led, tr, TrustedBudgetConfig(256,10000,128),
    hard_cap_attestation={att!r},
    trusted_verifiers={{"verifier-1": ed25519_public_key(bytes([7]*32)).hex()}},
    hard_cap_evidence_bytes={EVIDENCE!r}, now_fn=lambda: now)
c("bull", "p", "k", max_output_tokens=100)
"""], capture_output=True)
    assert child.returncode == 4, child.stderr
    led = Ledger(CFG, "after", store_path=store, research_key="SYN-FUND-001",
                 now_fn=lambda: NOW)
    res = list(led.reservations.values())
    assert len(res) == 1 and res[0]["status"] == "orphaned", res
    assert led.total_spent == 0 and led.remaining("bull") < 0.2  # held, not free
check("F5 crash during transport: reservation orphaned-held, budget not freed",
      t_crash_transport)

# 6 concurrent unfreeze same authorization: exactly one wins; replay refused
PORT = 18743; DATA = f"{TMP}/audit-data"
def start_service():
    p = subprocess.Popen([sys.executable, os.path.join(CODE, "audit_service.py"),
                          DATA, str(PORT)], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/pubkeys", timeout=1)
            return p
        except Exception: time.sleep(0.1)
    raise RuntimeError("audit service did not start")
svc = start_service()
PUB = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/pubkeys").read())
AUTH_SEED, REV_SEED = bytes([1] * 32), bytes([2] * 32)
IDENT = {"alice": {"role": "authorizer",
                   "public_key_hex": ed25519_public_key(AUTH_SEED).hex()},
         "bob": {"role": "reviewer",
                 "public_key_hex": ed25519_public_key(REV_SEED).hex()},
         "exec-1": {"role": "executor", "public_key_hex": "00" * 32}}
def t_concurrent_unfreeze():
    store = f"{TMP}/unfreeze-race.json"
    def mk():
        return Ledger(CFG, "supp", store_path=store, research_key="SYN-FUND-001",
                      now_fn=lambda: NOW, trusted_identities=IDENT,
                      executor_id="exec-1",
                      audit_sink=RemoteAuditClient(f"http://127.0.0.1:{PORT}", PUB["all"]))
    led = mk()
    rid = led.reserve("audit", 100, 100, peak=True)
    try:
        led.settle(rid, "audit", model="deepseek-flash", input_tokens=100,
                   output_tokens=100000, finish_reason="stop", peak=True)
    except BudgetExceeded: pass
    frz = led.summary()["budget_frozen"]; assert frz
    auth = {"authorization_id": "AUTH-RACE-1", "authorizer_id": "alice",
            "reviewer_id": "bob", "executor_id": "exec-1",
            "scope": "budget_unfreeze", "research_key": "SYN-FUND-001",
            "freeze_id": frz["freeze_id"], "reason": "reviewed",
            "issued_at": NOW.isoformat(),
            "expires_at": (NOW + datetime.timedelta(days=1)).isoformat(),
            "nonce": "race-nonce-1"}
    auth["authorizer_signature"] = ed25519_sign(AUTH_SEED, canonical_auth_bytes(auth)).hex()
    auth["reviewer_signature"] = ed25519_sign(REV_SEED, canonical_auth_bytes(auth)).hex()
    results = []
    def attempt():
        try:
            mk().unfreeze_budget(dict(auth)); results.append("ok")
        except Exception as e:
            results.append(type(e).__name__)
    threads = [threading.Thread(target=attempt) for _ in range(6)]
    [t.start() for t in threads]; [t.join(30) for t in threads]
    assert results.count("ok") == 1, results
    assert not mk().summary()["budget_frozen"]
    assert mk().verify_external_audit()
    expect_raises(lambda: mk().unfreeze_budget(dict(auth)), BudgetExceeded)  # replay
check("F5 concurrent unfreeze x6 same auth: exactly one wins, replay refused",
      t_concurrent_unfreeze)
svc.terminate(); svc.wait()

passed = sum(1 for _, ok, _ in R if ok)
print(f"\n{passed}/{len(R)} passed")
json.dump({"passed": passed, "total": len(R),
           "results": [{"name": n, "ok": ok, "error": e} for n, ok, e in R]},
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "test-supplement-results.json"), "w"), indent=2)
sys.exit(0 if passed == len(R) else 1)
