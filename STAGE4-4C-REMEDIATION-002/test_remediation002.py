import copy, datetime, hashlib, json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.expanduser("~/workspace/custom-skills/fund-investment-research/scripts"))
sys.path.insert(0, os.path.join(HERE, "code"))
from common import load_config
from ledger import Ledger, BudgetExceeded
from per_request_caller import PerRequestCaller, HardCapRefused
from budget_guard import (input_token_upper_bound, TokenBoundError,
                          ed25519_sign, ed25519_public_key,
                          canonical_auth_bytes, FileAuditSink)

NOW = datetime.datetime(2027, 1, 2, 3, 0, tzinfo=datetime.timezone.utc)
def cfg():
    c = copy.deepcopy(load_config()); c["model"]["max_output_tokens"] = 2500
    c["pricing_cny_per_million_tokens"].update(
        {"input_offpeak": 1.05, "output_offpeak": 4.20, "verified_at": "2027-01-01"})
    return c
SK = {"user-approver": bytes([1]) * 32, "independent-reviewer": bytes([2]) * 32,
      "attacker": bytes([9]) * 32}
REG = {"user-approver": {"role": "authorizer",
                         "public_key_hex": ed25519_public_key(SK["user-approver"]).hex()},
       "independent-reviewer": {"role": "reviewer",
                                "public_key_hex": ed25519_public_key(SK["independent-reviewer"]).hex()},
       "muse-executor": {"role": "executor"}}
def make(d, key="synfund001:2027-01-01"):
    sink = FileAuditSink.from_key_file(os.path.join(d, "audit", "audit.log"),
                                       os.path.join(d, "audit", "audit.key"))
    led = Ledger(cfg(), "RUN-TEST", store_path=os.path.join(d, "ledger.json"),
                 research_key=key, now_fn=lambda: NOW,
                 trusted_identities=REG, executor_id="muse-executor",
                 audit_sink=sink)
    return led, sink
def freeze(led):
    rid = led.reserve("audit", 6000, 2500, peak=False)
    led.settle(rid, "audit", model="m", input_tokens=7825,
               output_tokens=3768, finish_reason="stop", peak=False)
    return led.summary()["budget_frozen"]
def signed_auth(frz, aid="AUTH-1", nonce="n1", issued=None, expires=None,
                authorizer="user-approver", reviewer="independent-reviewer",
                executor="muse-executor", sign_a=None, sign_r=None):
    a = {"authorization_id": aid, "authorizer_id": authorizer,
         "reviewer_id": reviewer, "executor_id": executor,
         "scope": "budget_unfreeze", "research_key": "synfund001:2027-01-01",
         "freeze_id": frz["freeze_id"], "reason": "reviewed",
         "issued_at": (issued or NOW - datetime.timedelta(hours=1)).isoformat(),
         "expires_at": (expires or NOW + datetime.timedelta(hours=1)).isoformat(),
         "nonce": nonce}
    msg = canonical_auth_bytes(a)
    a["authorizer_signature"] = ed25519_sign(SK[sign_a or authorizer], msg).hex() \
        if (sign_a or authorizer) in SK else "00" * 64
    a["reviewer_signature"] = ed25519_sign(SK[sign_r or reviewer], msg).hex() \
        if (sign_r or reviewer) in SK else "00" * 64
    return a
def cap(micro=900_000, age_h=0):
    return {"type": "subkey_quota", "cap_micro": micro,
            "verified_at": (NOW - datetime.timedelta(hours=age_h)).isoformat(),
            "evidence_ref": "stub-attestation"}
R = []
def check(name, ok, detail=""):
    R.append({"name": name, "passed": bool(ok), "detail": str(detail)[:300]})
    print(name, ok, detail)

# A F1-1 token bound: long EN / CJK / mixed / special; bound >= UTF-8 bytes
cases = {"long_en": "word " * 4000, "cjk": "基金净值估值持仓" * 1000,
         "mixed": "Bull多头 Bear空头 12345 " * 500,
         "special": "🎉🚀\n\t{\"a\":1} éè ∑√π " * 500}
okA = True; det = {}
for k, t in cases.items():
    b = input_token_upper_bound(t, 256); nb = len(t.encode("utf-8"))
    det[k] = {"chars": len(t), "utf8_bytes": nb, "bound": b}
    okA &= b == nb + 256 and b >= nb
okA &= det["cjk"]["bound"] > det["cjk"]["chars"] * 2  # chars would under-reserve
check("A1 字节上界覆盖长英文/中文/混合/特殊字符", okA, det)
# A2 unknown overhead / surrogate / over-cap refuse, zero send
sent = []
led, _ = make(tempfile.mkdtemp())
for kwargs, prompt in [({"template_overhead_tokens": None}, "x"),
                       ({"template_overhead_tokens": 256}, "\ud800bad"),
                       ({"template_overhead_tokens": 256,
                         "max_input_token_bound": 100}, "x" * 500)]:
    try:
        PerRequestCaller(led, lambda p: sent.append(p), provider_hard_cap=cap(),
                         now_fn=lambda: NOW, **kwargs)(
            "bull", prompt, "y", max_output_tokens=2500)
        okA2 = False
    except (TokenBoundError, ValueError):
        okA2 = True
    if not okA2:
        break
check("A2 overhead未知/代理字符/超输入上限拒绝且零发送", okA2 and sent == [])
# A3 schema rerun: bound-sized separate reservations, no freeze
d = tempfile.mkdtemp(); led, _ = make(d); sent3 = []
def tr(payload):
    sent3.append(payload)
    if len(sent3) == 1:
        return {"model": "deepseek-flash", "choices": [{"finish_reason": "stop",
                "message": {"content": "not json"}}],
                "usage": {"prompt_tokens": 3907, "completion_tokens": 2500}}
    return {"model": "deepseek-flash", "choices": [{"finish_reason": "stop",
            "message": {"content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 3918, "completion_tokens": 1268}}
caller = PerRequestCaller(led, tr, format_suffix={"audit": "F" * 500},
                          template_overhead_tokens=256,
                          provider_hard_cap=cap(150_000), now_fn=lambda: NOW)
# cap must stay <= remaining after first settle; refresh attestation between
# requests is caller duty -- stub: raise remaining headroom by small usage is
# already ensured (role/global remaining >> cap check uses global remaining)
resp = caller("audit", "P" * 3000, "M" * 3000, max_output_tokens=2500)
s = led.summary()
check("A3 Schema重跑逐请求上界预留不冻结",
      caller.actual_requests == 2 and len(s["entries"]) == 2
      and not s["budget_frozen"]
      and all(e["over_reservation_cny"] == 0 for e in s["entries"])
      and all(r["est_input_token_bound"] >= 6500 for r in caller.records),
      [r["est_input_token_bound"] for r in caller.records])

# B F1-4 hard-cap gate
for name, hc in [("absent", None), ("over_remaining", cap(2_000_000)),
                 ("stale", cap(900_000, age_h=25))]:
    sentb = []; ledb, _ = make(tempfile.mkdtemp())
    try:
        PerRequestCaller(ledb, lambda p: sentb.append(p),
                         template_overhead_tokens=256, provider_hard_cap=hc,
                         now_fn=lambda: NOW)("bull", "x", "y", max_output_tokens=2500)
        okb = False
    except HardCapRefused:
        okb = True
    check(f"B1 硬顶{name}拒绝零发送", okb and sentb == [])
# B2 provider ignores max_tokens (false/absent real cap): breach possible,
# freeze is post-hoc only -- proves absolute cap needs provider-side cap
ledb, _ = make(tempfile.mkdtemp())
def tr_huge(payload):
    return {"model": "deepseek-flash", "choices": [{"finish_reason": "stop",
            "message": {"content": "x"}}],
            "usage": {"prompt_tokens": 5000, "completion_tokens": 500000}}
try:
    PerRequestCaller(ledb, tr_huge, template_overhead_tokens=256,
                     provider_hard_cap=cap(900_000), now_fn=lambda: NOW)(
        "bull", "x", "y", max_output_tokens=2500)
except BudgetExceeded:
    pass
sb = ledb.summary()
check("B2 服务商无视max_tokens时单请求可破¥1(事后冻结非事前防超)",
      sb["total_spent_cny"] > 1.0 and bool(sb["budget_frozen"]),
      f"spent={sb['total_spent_cny']:.4f}")

# C F1-2 signed authorization attacks
d = tempfile.mkdtemp(); led, sink = make(d); frz = freeze(led)
spent0 = led.summary()["total_spent_micro"]
attacks = {
    "unsigned_dict": {k: v for k, v in signed_auth(frz).items()
                      if "signature" not in k},
    "attacker_signed": signed_auth(frz, sign_a="attacker", sign_r="attacker"),
    "reviewer_impersonated_by_authorizer_key":
        signed_auth(frz, sign_r="user-approver"),
    "executor_equals_authorizer": signed_auth(frz, executor="user-approver"),
    "expired": signed_auth(frz, issued=NOW - datetime.timedelta(days=2),
                           expires=NOW - datetime.timedelta(days=1)),
    "tampered_after_signing": dict(signed_auth(frz), reason="changed"),
}
okc = True
for name, a in attacks.items():
    try:
        led.unfreeze_budget(a); okc = False; print("  attack succeeded:", name)
    except BudgetExceeded:
        pass
check("C1 伪造/冒用/身份重合/过期/篡改授权全拒", okc
      and bool(led.summary()["budget_frozen"]))
led.unfreeze_budget(signed_auth(frz))
s = led.summary()
check("C2 双签合规解冻成功且不重置+外部审计可核",
      not s["budget_frozen"] and s["total_spent_micro"] == spent0
      and led.verify_external_audit() and led.verify_freeze_history())
frz2 = freeze(led)  # freeze again; replay old authorization
try:
    led.unfreeze_budget(signed_auth(frz)); okr = False
except BudgetExceeded:
    okr = True
# replay with new freeze_id but same authorization_id/nonce, validly signed
try:
    led.unfreeze_budget(signed_auth(frz2, aid="AUTH-1", nonce="n1")); okr2 = False
except BudgetExceeded:
    okr2 = True
led.unfreeze_budget(signed_auth(frz2, aid="AUTH-2", nonce="n2"))
check("C3 重放旧授权/同id同nonce全拒,新授权可解冻",
      okr and okr2 and not led.summary()["budget_frozen"]
      and led.verify_external_audit())

# D F1-3 audit tamper attacks (fresh frozen ledger each)
def attack_case(mutator):
    d = tempfile.mkdtemp(); led, sink = make(d); frz = freeze(led)
    mutator(d, led, sink)
    return led, frz
def edit_local(d, led, sink):
    p = os.path.join(d, "ledger.json"); st = json.load(open(p)); k = list(st)[0]
    st[k]["freeze_history"][0]["over_micro"] = 0; json.dump(st, open(p, "w"))
def delete_local(d, led, sink):
    p = os.path.join(d, "ledger.json"); st = json.load(open(p)); k = list(st)[0]
    st[k]["freeze_history"] = []; json.dump(st, open(p, "w"))
def rewrite_local_chain(d, led, sink):
    p = os.path.join(d, "ledger.json"); st = json.load(open(p)); k = list(st)[0]
    h = st[k]["freeze_history"][0]; h["over_micro"] = 0
    body = {kk: vv for kk, vv in h.items() if kk != "entry_hash"}
    h["entry_hash"] = hashlib.sha256(json.dumps(
        body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    json.dump(st, open(p, "w"))
def edit_external(d, led, sink):
    lines = open(sink.path).readlines(); e = json.loads(lines[0])
    e["over_micro"] = 0; lines[0] = json.dumps(e) + "\n"
    open(sink.path, "w").writelines(lines)
def delete_external_tail(d, led, sink):
    open(sink.path, "w").write("")
def rewrite_external_no_key(d, led, sink):
    e = sink.entries()[0]; e["over_micro"] = 0
    body = {kk: vv for kk, vv in e.items() if kk not in ("entry_hash", "signature")}
    e["entry_hash"] = hashlib.sha256(json.dumps(
        body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    e["signature"] = "00" * 32
    open(sink.path, "w").write(json.dumps(e) + "\n")
for name, mut in [("修改本地记录", edit_local), ("删除本地记录", delete_local),
                  ("重写整条本地哈希链", rewrite_local_chain),
                  ("修改外部记录", edit_external),
                  ("删除外部尾部", delete_external_tail),
                  ("无密钥重写外部链", rewrite_external_no_key)]:
    led, frz = attack_case(mut)
    local_ok = led.verify_freeze_history()
    ext_ok = led.verify_external_audit()
    try:
        led.unfreeze_budget(signed_auth(frz)); unfreeze_ok = True
    except BudgetExceeded:
        unfreeze_ok = False
    check(f"D {name}:外部核对失败且解冻被拒",
          ext_ok is False and unfreeze_ok is False,
          f"local_chain_ok={local_ok} external_ok={ext_ok}")
# D-note: rewrite_local_chain passes local-only check -- documented limit
led, frz = attack_case(rewrite_local_chain)
check("D注 重写本地链可骗过本地校验(普通哈希链非防伪造)",
      led.verify_freeze_history() is True
      and led.verify_external_audit() is False)

print(json.dumps({"passed": sum(r["passed"] for r in R), "total": len(R)},
                 ensure_ascii=False))
open(os.path.join(HERE, "test-results.json"), "w").write(
    json.dumps(R, ensure_ascii=False, indent=2))
sys.exit(0 if all(r["passed"] for r in R) else 1)
