#!/usr/bin/env python3
"""Stage3-fix supplementary pressure tests A-L (+ legitimate release M).
Simulated data only. Writes tests/results/stage3-fix-test-results.json."""
import copy, json, multiprocessing as mp, os, sys, tempfile, unittest
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL, "scripts"))
from common import load_config, canonical, sha256_text
from gate_check import check_gate
import veto_state
from veto_state import VetoStateError
from ledger import Ledger, BudgetExceeded, PricingError
from run_research import run_research, MockCaller, StageFailure

RESULTS = []
def record(no, name, inp, expected, actual, passed, files):
    RESULTS.append({"test_no": no, "name": name, "input": inp, "expected": expected,
                    "actual": actual, "passed": bool(passed), "program_files": files})

def chair(state): return {"decision_state": state, "confidence": 0.5,
    "change_conditions": [{"indicator": "x", "source": "y", "horizon": "1Q"}]}
def init_veto(p, active=True, fund="TEST01"):
    auth = veto_state.register_authorization(p, {
        "authorization_id": "AUTH-INIT-" + os.path.basename(os.path.dirname(p)),
        "authorizer_id": "human-authorizer", "reviewer_id": "human-reviewer",
        "scope": "veto_state_init", "fund_code": fund, "issued_at": "2027-01-01T00:00:00+00:00"})
    veto_state.initialize_state(p, fund_code=fund, authorization=auth,
        signed_by="risk-officer-1", veto_active=active, veto_reasons=["证据不足"])
    return p
EV = [{"id": "B1", "claim": "c", "source_original": "s", "stat_period": "2026",
       "disclosure_date": "2026-12-01", "available_date": "2026-12-01", "caliber": "x",
       "grade": "已核实事实", "revision_status": "原始值", "missing_estimate_mark": "无"},
      {"id": "S1", "claim": "c2", "source_original": "s", "stat_period": "2026",
       "disclosure_date": "2026-12-01", "available_date": "2026-12-01", "caliber": "x",
       "grade": "有条件成立", "revision_status": "原始值", "missing_estimate_mark": "无"}]
CLAIMS = [{"claim_id": "C1", "text": "ok B1", "evidence_ids": ["B1"]}]
MATS = [{"name": "c", "owner": "common", "content": "c"},
        {"name": "b", "owner": "bull", "content": "B1"},
        {"name": "s", "owner": "bear", "content": "S1"}]
def resp(risk_structured, chair_state="DEFER_DECISION", audit_verdict="pass"):
    r = {x: [{"text": f"{x} report"}] for x in ("bull", "bear", "rebuttal")}
    r["audit"] = [{"text": "audit", "structured": {"claim_verdicts":
                   [{"claim_id": "C1", "verdict": audit_verdict, "reason": "semantic"}]}}]
    r["risk"] = [{"text": "risk", "structured": risk_structured}]
    r["chair"] = [{"text": "chair", "structured": chair(chair_state)}]
    return r
RISK_OK = {"veto_active": True, "veto_reasons": ["证据不足"], "evidence_ids": ["S1"],
           "signed": True, "signed_by": "risk-officer-1"}

def _concurrent_append(p, tag):
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    import veto_state as vs
    vs.append_decision(p, fund_code="TEST01", veto_active=True, veto_reasons=[tag],
                       evidence_ids=[], run_id=f"RUN-{tag}", signed=True,
                       signed_by="risk-officer-1")

class Fix(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()
    def run_it(self, caller, p=None, **kw):
        return run_research(fund_code="TEST01", fund_name="t", cutoff_date="2026-12-31",
            materials=MATS, evidence_index=EV, claims=CLAIMS,
            veto_state_path=p or init_veto(os.path.join(self.d, "v.json")),
            caller=caller, **kw)

    def testA_decision_cannot_release(self):
        p = init_veto(os.path.join(self.d, "v.json"), active=True)
        try:
            veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
                veto_reasons=[], evidence_ids=[], run_id="R", signed=True, signed_by="risk-officer-1")
            ok, act = False, "deactivation allowed (BAD)"
        except PermissionError as e: ok, act = True, str(e)
        ok = ok and veto_state.current_veto(p)["veto_active"] is True
        record("A", "普通decision不能解除历史有效否决", "decision veto_active=false after active",
               "PermissionError, veto stays active", act, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testB_forged_authorization(self):
        p = init_veto(os.path.join(self.d, "v.json"), active=True)
        cur = veto_state.current_veto(p)["veto_id"]; acts = []
        for auth, reviewer in [("yes-authorized", "someone"),
                               ({"authorization_id": "FORGED-1", "authorizer_id": "a",
                                 "reviewer_id": "r", "scope": "veto_release",
                                 "fund_code": "TEST01", "target_veto_id": cur,
                                 "issued_at": "2027-01-01T00:00:00+00:00",
                                 "content_hash": "0"*64}, "r")]:
            try:
                veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
                    veto_reasons=[], evidence_ids=[], run_id="R", signed=True,
                    signed_by="risk-officer-1", action="release",
                    authorization=auth, reviewer=reviewer)
                acts.append("release allowed (BAD)")
            except PermissionError as e: acts.append(f"denied: {e}")
        ok = all(a.startswith("denied") for a in acts) and veto_state.current_veto(p)["veto_active"]
        record("B", "伪造非空authorization/reviewer不能解除", "bare strings + fabricated unregistered record",
               "both denied, veto stays", acts, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testC_signed_missing(self):
        rd = {k: v for k, v in RISK_OK.items() if k != "signed"}
        out = self.run_it(MockCaller(resp(rd)))
        ok = out["status"] == "BLOCKED" and out["decision"] is None
        record("C", "signed字段缺失阻断", "risk structured without signed",
               "run BLOCKED, no decision", out["blocked_reason"], ok, ["scripts/run_research.py"])
        self.assertTrue(ok)
    def testD_structured_missing(self):
        out = self.run_it(MockCaller(resp(None)))
        ok = out["status"] == "BLOCKED" and out["decision"] is None
        record("D", "structured风险官结果缺失阻断", "risk structured=None",
               "run BLOCKED, no decision", out["blocked_reason"], ok, ["scripts/run_research.py"])
        self.assertTrue(ok)
    def testE_missing_file_no_auto_init(self):
        p = os.path.join(self.d, "gone.json")
        caller = MockCaller(resp(RISK_OK))
        out = self.run_it(caller, p=p)
        ok = out["status"] == "BLOCKED" and not os.path.exists(p) and len(caller.calls) == 0
        record("E", "否决文件丢失不自动初始化", "run with missing veto file",
               "BLOCKED, file not created, zero model calls",
               {"reason": out["blocked_reason"], "file_exists": os.path.exists(p),
                "model_calls": len(caller.calls)}, ok, ["scripts/run_research.py", "scripts/veto_state.py"])
        self.assertTrue(ok)
    def testF_whole_chain_rewrite_anchor(self):
        p = init_veto(os.path.join(self.d, "v.json"), active=True)
        data = json.load(open(p))
        # attacker rewrites history and recomputes entire chain correctly
        data["records"][0]["veto_active"] = False
        data["records"][0]["veto_reasons"] = ["tampered-clean"]
        data["records"][0]["record_hash"] = veto_state._record_hash(data["records"][0])
        json.dump(data, open(p, "w"))
        v = check_gate(chair("HOLD_OBSERVE"), p)
        ok = not v["pass"] and any("anchor" in r for r in v["reasons"])
        record("F", "整链重算篡改由锚点识别", "rewrite record + recompute chain, anchor untouched",
               "gate blocks on anchor mismatch", v, ok, ["scripts/veto_state.py", "scripts/gate_check.py"])
        self.assertTrue(ok)
    def testG_concurrent_writes(self):
        p = init_veto(os.path.join(self.d, "v.json"), active=True)
        procs = [mp.Process(target=_concurrent_append, args=(p, t)) for t in ("w1", "w2")]
        [x.start() for x in procs]; [x.join(30) for x in procs]
        data = veto_state.load_state(p)
        reasons = [r["veto_reasons"] for r in data["records"]]
        ok = all(x.exitcode == 0 for x in procs) and len(data["records"]) == 3 \
            and ["w1"] in reasons and ["w2"] in reasons
        record("G", "并发风险官写入不丢记录", "2 processes append simultaneously",
               "both records present, chain+anchor valid",
               {"exitcodes": [x.exitcode for x in procs], "records": len(data["records"]), "reasons": reasons},
               ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testH_restart_cumulative_budget(self):
        store = os.path.join(self.d, "budget.json"); cfg = load_config()
        led1 = Ledger(cfg, "RUN-1", store_path=store, research_key="TEST01:obj")
        led1.charge("bull", model="m", input_tokens=20000, output_tokens=20000, finish_reason="stop", peak=False)
        spent1 = led1.total_spent
        led2 = Ledger(cfg, "RUN-2-NEW-ID", store_path=store, research_key="TEST01:obj")
        ok = abs(led2.total_spent - spent1) < 1e-12 and led2.role_spent["bull"] > 0 \
            and "RUN-1" in led2.run_ids
        record("H", "重启后同一目标累计原预算", "new run_id, same research_key, persistent store",
               "spent carried over, not reset",
               {"spent_run1": spent1, "spent_after_restart": led2.total_spent, "run_ids": led2.run_ids},
               ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testI_pre_call_reservation_blocks_call(self):
        p = init_veto(os.path.join(self.d, "v.json"))
        store = os.path.join(self.d, "budget-ledger.json"); cfg = load_config()
        led = Ledger(cfg, "RUN-PRIOR", store_path=store, research_key="TEST01:2026-12-31")
        led.charge("bull", model="m", input_tokens=1000, output_tokens=45000, finish_reason="stop", peak=False)  # ~0.181 of 0.20
        caller = MockCaller(resp(RISK_OK))
        try:
            self.run_it(caller, p=p); ok, act = False, "run proceeded (BAD)"
        except StageFailure as e: ok, act = True, str(e)
        ok = ok and len(caller.calls) == 0
        record("I", "调用前预算不足不得调用模型", "bull role nearly exhausted by prior run; reserve est > remaining",
               "StageFailure before caller, zero model calls",
               {"error": act, "model_calls": len(caller.calls)}, ok,
               ["scripts/ledger.py", "scripts/run_research.py"])
        self.assertTrue(ok)
    def testJ_role_budget_independent(self):
        cfg = load_config(); led = Ledger(cfg, "RUN-J")
        acts = []
        try:
            led.reserve("risk", 1000, 100000, peak=False)  # est ~0.401 > risk limit 0.10, global has room
            acts.append("reserve allowed (BAD)")
        except BudgetExceeded as e: acts.append(f"denied: {e}")
        bad_cfg = copy.deepcopy(cfg); bad_cfg["pricing_cny_per_million_tokens"]["input_offpeak"] = -1
        try: Ledger(bad_cfg, "RUN-J2"); acts.append("negative price allowed (BAD)")
        except PricingError as e: acts.append(f"denied: {e}")
        exp_cfg = copy.deepcopy(cfg); exp_cfg["pricing_cny_per_million_tokens"]["verified_at"] = "2020-01-01"
        try: Ledger(exp_cfg, "RUN-J3"); acts.append("expired price allowed (BAD)")
        except PricingError as e: acts.append(f"denied: {e}")
        ok = all(a.startswith("denied") for a in acts)
        record("J", "角色预算独立超限+价格校验", "risk reserve>role limit; negative price; expired price",
               "all denied pre-call", acts, ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testK_audit_model_quarantine_not_chair(self):
        # Superseded stricter rule (stage3 supplementary): ALL core claims
        # quarantined -> BLOCKED evidence-insufficient, chair/risk never run.
        caller = MockCaller(resp(RISK_OK, audit_verdict="quarantine"))
        out = self.run_it(caller)
        roles_called = [c["role"] for c in caller.calls]
        ok = out["status"] == "BLOCKED" and out["decision"] is None \
            and out.get("evidence_insufficient") is True \
            and out["audit"]["quarantined"][0]["claim_id"] == "C1" \
            and "chair" not in roles_called and "risk" not in roles_called
        record("K", "审计模型未通过不进Chair;全核心隔离BLOCKED(补充修复收紧)",
               "model audit quarantines sole core claim C1 (program audit passes it)",
               "BLOCKED evidence-insufficient, chair/risk not called, quarantine list kept",
               {"audit": out["audit"], "status": out["status"], "roles_called": roles_called}, ok,
               ["scripts/audit_citations.py", "scripts/run_research.py"])
        self.assertTrue(ok)
    def testL_gate_failure_no_delivery(self):
        out = self.run_it(MockCaller(resp(RISK_OK, chair_state="ADD_RESEARCH")))
        ok = out["status"] == "BLOCKED" and out["deliverable"] is False and out["decision"] is None
        record("L", "门禁失败不交付正式决策", "active veto + chair ADD_RESEARCH",
               "status BLOCKED, decision withheld (None)",
               {"status": out["status"], "decision": out["decision"], "reason": out["blocked_reason"]},
               ok, ["scripts/run_research.py", "scripts/gate_check.py"])
        self.assertTrue(ok)
    def testM_legitimate_release(self):
        p = init_veto(os.path.join(self.d, "v.json"), active=True)
        cur = veto_state.current_veto(p)["veto_id"]
        auth = veto_state.register_authorization(p, {
            "authorization_id": "AUTH-REL-1", "authorizer_id": "human-authorizer",
            "reviewer_id": "human-reviewer", "scope": "veto_release", "fund_code": "TEST01",
            "target_veto_id": cur, "issued_at": "2027-01-01T00:00:00+00:00",
            "expires_at": "2099-01-01T00:00:00+00:00"})
        rec = veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
            veto_reasons=["re-review passed"], evidence_ids=["B1"], run_id="R",
            signed=True, signed_by="risk-officer-1", action="release",
            authorization=auth, reviewer="human-reviewer")
        ok = rec["veto_active"] is False and check_gate(chair("HOLD_OBSERVE"), p)["pass"]
        record("M", "合法注册授权可解除(机制可用性)", "registered single-use authorization + reviewer match",
               "release succeeds, gate passes HOLD", rec["veto_id"], ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Fix)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    out_dir = os.path.join(SKILL, "tests", "results"); os.makedirs(out_dir, exist_ok=True)
    passed = sum(1 for r in RESULTS if r["passed"])
    with open(os.path.join(out_dir, "stage3-fix-test-results.json"), "w", encoding="utf-8") as f:
        json.dump({"supplementary_passed": passed, "supplementary_total": len(RESULTS),
                   "unittest_ok": result.wasSuccessful(), "results": RESULTS},
                  f, ensure_ascii=False, indent=2)
    print(f"SUPPLEMENTARY A-M: {passed}/{len(RESULTS)} passed")
    sys.exit(0 if result.wasSuccessful() and passed == len(RESULTS) else 1)
