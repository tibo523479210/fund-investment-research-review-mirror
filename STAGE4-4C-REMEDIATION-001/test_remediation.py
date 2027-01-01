import copy, json, os, sys, tempfile
sys.path.insert(0, os.path.expanduser("~/workspace/custom-skills/fund-investment-research/scripts"))
sys.path.insert(0, "/tmp/remed/code")  # patched ledger/common win
from common import load_config
from ledger import Ledger, BudgetExceeded
from per_request_caller import PerRequestCaller, build_payload

def cfg():
    c = copy.deepcopy(load_config()); c["model"]["max_output_tokens"] = 2500
    c["pricing_cny_per_million_tokens"].update(
        {"input_offpeak": 1.05, "output_offpeak": 4.20, "verified_at": "2027-01-01"})
    return c
def ledger(d, key="synfund001:2027-01-01"):
    return Ledger(cfg(), "RUN-TEST", store_path=os.path.join(d, "ledger.json"), research_key=key)
R = []
def check(name, ok, detail=""): R.append({"name": name, "passed": bool(ok), "detail": str(detail)[:400]}); print(name, ok, detail)

# T1 schema rerun: two actual requests, two reservations/settlements, no freeze
d = tempfile.mkdtemp(); led = ledger(d); sent = []
def transport_bad_then_good(payload):
    sent.append(payload)
    if len(sent) == 1:
        return {"model": "deepseek-flash", "choices": [{"finish_reason": "stop",
                "message": {"content": "not json"}}],
                "usage": {"prompt_tokens": 3907, "completion_tokens": 2500}}
    return {"model": "deepseek-flash", "choices": [{"finish_reason": "stop",
            "message": {"content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 3918, "completion_tokens": 1268}}
caller = PerRequestCaller(led, transport_bad_then_good, format_suffix={"audit": "F" * 500})
resp = caller("audit", "P" * 3000, "M" * 3000, max_output_tokens=2500)
s = led.summary()
check("T1 schema重跑两次请求分别预留结算不冻结",
      caller.actual_requests == 2 and len(s["entries"]) == 2 and not s["budget_frozen"]
      and all(e["over_reservation_cny"] == 0 for e in s["entries"])
      and resp["structured"] == {"ok": True}, f"entries={len(s['entries'])} frozen={s['budget_frozen']}")

# T2 old aggregation pattern would exceed: aggregated usage vs single reservation -> freeze (regression proof)
d2 = tempfile.mkdtemp(); led2 = ledger(d2)
rid = led2.reserve("audit", 6000, 2500, peak=False)
led2.settle(rid, "audit", model="m", input_tokens=3907 + 3918,
            output_tokens=2500 + 1268, finish_reason="stop", peak=False)
check("T2 旧聚合结算超预留触发冻结(复现)", bool(led2.summary()["budget_frozen"]),
      led2.summary()["budget_frozen"])

# T3 frozen: any new reserve/request refused, transport never invoked
sent3 = []
caller3 = PerRequestCaller(led2, lambda p: sent3.append(p))
try:
    caller3("audit", "x", "y", max_output_tokens=2500); refused = False
except BudgetExceeded: refused = True
check("T3 冻结期间新请求被拒且未发送", refused and sent3 == [] and caller3.actual_requests == 0)

# T4 ordinary unfreeze attempts refused; authorized unfreeze works, totals preserved
frz = led2.summary()["budget_frozen"]; spent_before = led2.summary()["total_spent_micro"]
bad = [None, {}, {"authorization_id": "A", "authorizer_id": "u", "reviewer_id": "u",
       "scope": "budget_unfreeze", "research_key": "synfund001:2027-01-01",
       "freeze_id": frz["freeze_id"], "reason": "r", "issued_at": "t"},
       {"authorization_id": "A", "authorizer_id": "u", "reviewer_id": "v",
        "scope": "budget_unfreeze", "research_key": "other:2027-01-01",
        "freeze_id": frz["freeze_id"], "reason": "r", "issued_at": "t"},
       {"authorization_id": "A", "authorizer_id": "u", "reviewer_id": "v",
        "scope": "budget_unfreeze", "research_key": "synfund001:2027-01-01",
        "freeze_id": "FRZ-stale", "reason": "r", "issued_at": "t"}]
refused_all = True
for b in bad:
    try: led2.unfreeze_budget(b); refused_all = False
    except BudgetExceeded: pass
check("T4a 无授权/同人/错key/过期freeze_id解冻全拒", refused_all and bool(led2.summary()["budget_frozen"]))
audit = led2.unfreeze_budget({"authorization_id": "AUTH-UNFREEZE-001", "authorizer_id": "user",
    "reviewer_id": "independent-reviewer", "scope": "budget_unfreeze",
    "research_key": "synfund001:2027-01-01", "freeze_id": frz["freeze_id"],
    "reason": "reviewed", "issued_at": "2027-01-02T00:00:00+00:00"})
s2 = led2.summary()
check("T4b 授权解冻成功且累计/条目不重置",
      not s2["budget_frozen"] and s2["total_spent_micro"] == spent_before
      and len(s2["entries"]) == 1 and led2.verify_freeze_history()
      and [e["event"] for e in s2["freeze_history"]] == ["frozen", "unfrozen"], audit["entry_hash"][:16])

# T5 tamper detection: edit freeze history in store -> chain fails
store = json.load(open(os.path.join(d2, "ledger.json")))
k = list(store)[0]; store[k]["freeze_history"][0]["over_micro"] = 0
json.dump(store, open(os.path.join(d2, "ledger.json"), "w"))
check("T5 篡改冻结审计记录哈希链检出", led2.verify_freeze_history() is False)

# T6 payload: max_output_tokens forwarded as max_tokens, parameter-driven
p1 = build_payload("deepseek-flash", "hi", 2500); p2 = build_payload("deepseek-flash", "hi", 777)
check("T6 HTTP请求体max_tokens由参数驱动",
      p1["max_tokens"] == 2500 and p2["max_tokens"] == 777 and p1["model"] == "deepseek-flash"
      and p1["messages"][0]["content"] == "hi", json.dumps(p1)[:200])
# T7 uncapped call refused before transport
sent7 = []
try:
    PerRequestCaller(ledger(tempfile.mkdtemp()), lambda p: sent7.append(p))("bull", "x", "y")
    ok7 = False
except ValueError: ok7 = True
check("T7 无max_output_tokens拒绝调用", ok7 and sent7 == [])

print(json.dumps({"passed": sum(r["passed"] for r in R), "total": len(R), "results": R}, ensure_ascii=False))
open("/tmp/remed/results.json", "w").write(json.dumps(R, ensure_ascii=False, indent=2))
sys.exit(0 if all(r["passed"] for r in R) else 1)
