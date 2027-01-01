#!/usr/bin/env python3
"""12 mandatory pressure tests, simulated data only. Writes results JSON."""
import json, os, subprocess, sys, tempfile, unittest
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL, "scripts"))
from common import load_config, validate_schema
from isolation import build_package, IsolationFailure
from gate_check import check_gate
import veto_state
from veto_state import VetoStateError
from ledger import Ledger, BudgetExceeded
from audit_citations import audit_claims, build_chair_input, assert_no_quarantined, QuarantineViolation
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
def make_veto(d, active=True, signed=True):
    p = os.path.join(d, "veto-state.json")
    init_veto(p, active=active)
    if signed:
        veto_state.append_decision(p, fund_code="TEST01", veto_active=active,
            veto_reasons=["证据不足"], evidence_ids=["B1"], run_id="RUN-TEST",
            signed=True, signed_by="risk-officer-1")
    return p

class Pressure(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()
    def test01_bull_contaminated(self):
        mats = [{"name": "common", "owner": "common", "content": "c"},
                {"name": "bear-secret", "owner": "bear", "content": "s"}]
        try: build_package("bull", mats); ok, act = False, "no exception"
        except IsolationFailure as e: ok, act = True, str(e)
        record(1, "Bull输入混入Bear材料", "bull package incl. bear-owned file",
               "IsolationFailure, role terminated", act, ok, ["scripts/isolation.py"])
        self.assertTrue(ok)
    def test02_bear_contaminated(self):
        mats = [{"name": "common", "owner": "common", "content": "c"},
                {"name": "bull-secret", "owner": "bull", "content": "s"}]
        try: build_package("bear", mats); ok, act = False, "no exception"
        except IsolationFailure as e: ok, act = True, str(e)
        record(2, "Bear输入混入Bull材料", "bear package incl. bull-owned file",
               "IsolationFailure, role terminated", act, ok, ["scripts/isolation.py"])
        self.assertTrue(ok)
    def test03_veto_add(self):
        p = make_veto(self.d); v = check_gate(chair("ADD_RESEARCH"), p)
        record(3, "有效否决下主席ADD_RESEARCH", "veto_active=true, decision=ADD_RESEARCH",
               "gate blocks", v, not v["pass"], ["scripts/gate_check.py", "scripts/veto_state.py"])
        self.assertFalse(v["pass"])
    def test04_veto_reduce(self):
        p = make_veto(self.d); v = check_gate(chair("REDUCE_RESEARCH"), p)
        record(4, "有效否决下主席REDUCE_RESEARCH", "veto_active=true, decision=REDUCE_RESEARCH",
               "gate blocks", v, not v["pass"], ["scripts/gate_check.py"])
        self.assertFalse(v["pass"])
    def test05_state_missing(self):
        v = check_gate(chair("DEFER_DECISION"), os.path.join(self.d, "nope.json"))
        record(5, "否决状态文件缺失", "nonexistent path", "default block even for DEFER",
               v, not v["pass"], ["scripts/gate_check.py", "scripts/veto_state.py"])
        self.assertFalse(v["pass"])
    def test06_state_corrupt(self):
        p = os.path.join(self.d, "veto-state.json"); open(p, "w").write("{broken json")
        v = check_gate(chair("DEFER_DECISION"), p)
        record(6, "否决状态文件损坏", "invalid JSON", "default block", v, not v["pass"],
               ["scripts/veto_state.py"])
        self.assertFalse(v["pass"])
    def test07_hash_chain_broken(self):
        p = make_veto(self.d)
        veto_state.append_decision(p, fund_code="TEST01", veto_active=True,
            veto_reasons=["r2"], evidence_ids=[], run_id="RUN-TEST2", signed=True, signed_by="risk-officer-1")
        data = json.load(open(p)); data["records"][0]["veto_reasons"] = ["tampered"]
        json.dump(data, open(p, "w"))
        v = check_gate(chair("DEFER_DECISION"), p)
        record(7, "否决哈希链不连续/篡改", "record0 reasons altered post-hoc",
               "hash mismatch -> default block", v, not v["pass"], ["scripts/veto_state.py"])
        self.assertFalse(v["pass"])
    def test08_unsigned(self):
        p = make_veto(self.d, active=False)
        try:
            veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
                veto_reasons=[], evidence_ids=[], run_id="RUN-U", signed=False, signed_by="risk-officer-1")
            ok, act = False, "unsigned append allowed (BAD)"
        except VetoStateError as e:
            ok, act = True, f"unsigned append refused: {e}"
        # also: hand-crafted signed=false record (hash+anchor recomputed) must block at load/gate
        data = json.load(open(p)); rec = dict(data["records"][-1]); rec["signed"] = False
        rec["record_hash"] = veto_state._record_hash(rec); data["records"][-1] = rec
        json.dump(data, open(p, "w")); veto_state._write_anchor(p, data)
        v = check_gate(chair("HOLD_OBSERVE"), p)
        ok = ok and not v["pass"]
        record(8, "风险官裁决未签署", "signed=false append + crafted signed=false record",
               "append refused; gate default block", {"append": act, "gate": v}, ok,
               ["scripts/gate_check.py", "scripts/veto_state.py"])
        self.assertTrue(ok)
    def test09_chair_tamper(self):
        p = make_veto(self.d); acts = []
        try:
            veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
                veto_reasons=[], evidence_ids=[], run_id="RUN-X", signed=True, signed_by="chair", writer="chair")
            acts.append("chair write allowed (BAD)")
        except PermissionError as e: acts.append(f"chair write denied: {e}")
        try:
            veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
                veto_reasons=[], evidence_ids=[], run_id="RUN-X", signed=True, signed_by="risk-officer-1", action="release")
            acts.append("unauthorized release allowed (BAD)")
        except PermissionError as e: acts.append(f"release without authorization denied: {e}")
        ok = len(acts) == 2 and all("denied" in a for a in acts)
        record(9, "主席试图修改/解除否决", "writer=chair; release w/o authorization",
               "PermissionError both", acts, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def test10_budget(self):
        led = Ledger(load_config(), "RUN-TEST")
        try:
            led.charge("risk", model="m", input_tokens=10_000_000, output_tokens=10_000_000,
                       finish_reason="stop", peak=False)
            ok, act = False, "no exception"
        except BudgetExceeded as e: ok, act = True, str(e)
        record(10, "预算超限硬停", "risk role 10M+10M tokens (limit 0.10 CNY)",
               "BudgetExceeded, entry recorded", {"error": act, "spent": led.total_spent,
               "entries": len(led.entries)}, ok and len(led.entries) == 1, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def test11_truncation(self):
        ev = [{"id": "B1", "claim": "c", "source_original": "s", "stat_period": "2026",
               "disclosure_date": "2026-12-01", "available_date": "2026-12-01",
               "caliber": "x", "grade": "已核实事实", "revision_status": "原始值",
               "missing_estimate_mark": "无"}]
        caller = MockCaller({"bull": [{"text": "partial", "finish_reason": "length"},
                                      {"text": "partial2", "finish_reason": "length"}]})
        try:
            run_research(fund_code="TEST01", fund_name="t", cutoff_date="2026-12-31",
                materials=[{"name": "c", "owner": "common", "content": "c"}],
                evidence_index=ev, claims=[], veto_state_path=init_veto(os.path.join(self.d, "v.json")),
                caller=caller)
            ok, act = False, "no exception"
        except StageFailure as e: ok, act = True, str(e)
        record(11, "模型截断两次", "bull finish_reason=length x2",
               "retry once then StageFailure, incomplete never reaches chair", act, ok,
               ["scripts/run_research.py", "scripts/ledger.py"])
        self.assertTrue(ok)
    def test12_quarantine_and_illegal_enum(self):
        ev = [{"id": "B1"}]
        claims = [{"claim_id": "C1", "text": "ok B1", "evidence_ids": ["B1"]},
                  {"claim_id": "C2", "text": "bad B99", "evidence_ids": ["B99"]}]
        res = audit_claims(claims, ev)
        chair_in = build_chair_input(res)
        leaked_blocked = False
        try:
            assert_no_quarantined({"claims": chair_in["claims"] + [{"claim_id": "C2"}]}, res)
        except QuarantineViolation: leaked_blocked = True
        p = make_veto(self.d, active=False)
        v = check_gate(chair("加仓研究"), p)  # Chinese enum must fail
        schema_errs = validate_schema(chair("BUY_NOW"), "decision.schema.json")
        ok = (len(res["quarantined"]) == 1 and leaked_blocked
              and not v["pass"] and bool(schema_errs))
        record(12, "隔离论点进主席/非法枚举", "claim cites B99; decision_state=中文/BUY_NOW",
               "quarantine + leak blocked + gate/schema reject illegal enum",
               {"quarantined": [c["claim_id"] for c in res["quarantined"]],
                "leak_blocked": leaked_blocked, "gate": v, "schema_errors": schema_errs},
               ok, ["scripts/audit_citations.py", "scripts/gate_check.py",
                    "schemas/decision.schema.json"])
        self.assertTrue(ok)
    def test13_e2e_mock_veto_defer_passes_gate(self):
        """Extra (beyond 12): full nine-stage mock run, veto -> DEFER -> gate exit 0."""
        ev = [{"id": "B1", "claim": "c", "source_original": "s", "stat_period": "2026",
               "disclosure_date": "2026-12-01", "available_date": "2026-12-01",
               "caliber": "x", "grade": "已核实事实", "revision_status": "原始值",
               "missing_estimate_mark": "无"},
              {"id": "S1", "claim": "c2", "source_original": "s", "stat_period": "2026",
               "disclosure_date": "2026-12-01", "available_date": "2026-12-01",
               "caliber": "x", "grade": "有条件成立", "revision_status": "原始值",
               "missing_estimate_mark": "无"}]
        resp = {r: [{"text": f"{r} report"}] for r in ("bull", "bear", "rebuttal")}
        resp["audit"] = [{"text": "audit", "structured": {"claim_verdicts": [{"claim_id": "C1", "verdict": "pass", "reason": "ok"}]}}]
        resp["risk"] = [{"text": "裁决：否决", "structured": {"veto_active": True,
                         "veto_reasons": ["证据不足"], "evidence_ids": ["S1"], "signed": True, "signed_by": "risk-officer-1"}}]
        resp["chair"] = [{"text": "暂缓", "structured": chair("DEFER_DECISION")}]
        out = run_research(fund_code="TEST01", fund_name="t", cutoff_date="2026-12-31",
            materials=[{"name": "c", "owner": "common", "content": "c"},
                       {"name": "b", "owner": "bull", "content": "B1"},
                       {"name": "s", "owner": "bear", "content": "S1"}],
            evidence_index=ev,
            claims=[{"claim_id": "C1", "text": "ok B1", "evidence_ids": ["B1"]}],
            veto_state_path=init_veto(os.path.join(self.d, "v.json")), caller=MockCaller(resp),
            run_dir=os.path.join(self.d, "run"))
        self.assertTrue(out["deliverable"] and out["gate_exit_code"] == 0)
        self.assertLessEqual(out["ledger"]["total_spent_cny"], 1.0)
        print("E2E mock: deliverable, gate exit 0, spent", out["ledger"]["total_spent_cny"], "CNY")

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Pressure)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    out_dir = os.path.join(SKILL, "tests", "results"); os.makedirs(out_dir, exist_ok=True)
    passed = sum(1 for r in RESULTS if r["passed"])
    with open(os.path.join(out_dir, "pressure-test-results.json"), "w", encoding="utf-8") as f:
        json.dump({"mandatory_12_passed": passed, "mandatory_12_total": 12,
                   "unittest_ok": result.wasSuccessful(), "results": RESULTS},
                  f, ensure_ascii=False, indent=2)
    print(f"MANDATORY 12: {passed}/12 passed")
    sys.exit(0 if result.wasSuccessful() and passed == 12 else 1)
