#!/usr/bin/env python3
"""Stage3 fix3 tests: F1 quarantine leak via raw reports, F2 empty-core
block, F3 max_output_tokens caller classes, F4 ledger live reads.
Simulated data only. Writes tests/results/stage3-fix3-test-results.json."""
import json, multiprocessing as mp, os, sys, tempfile, unittest
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL, "scripts"))
from common import load_config
import veto_state
from ledger import Ledger
from run_research import run_research, MockCaller, caller_max_tokens_support
from audit_citations import evidence_insufficient_reason, all_core_quarantined

RESULTS = []
def record(no, name, inp, expected, actual, passed, files):
    RESULTS.append({"test_no": no, "name": name, "input": inp, "expected": expected,
                    "actual": actual, "passed": bool(passed), "program_files": files})

SECRET = "隔离秘密论点XYZ不得进入决策"
EV = [{"id": "B1", "claim": "c", "source_original": "s", "stat_period": "2026",
       "disclosure_date": "2026-12-01", "available_date": "2026-12-01", "caliber": "x",
       "grade": "已核实事实", "revision_status": "原始值", "missing_estimate_mark": "无"},
      {"id": "S1", "claim": "c2", "source_original": "s", "stat_period": "2026",
       "disclosure_date": "2026-12-01", "available_date": "2026-12-01", "caliber": "x",
       "grade": "有条件成立", "revision_status": "原始值", "missing_estimate_mark": "无"}]
MATS = [{"name": "c", "owner": "common", "content": "c"},
        {"name": "b", "owner": "bull", "content": "B1"},
        {"name": "s", "owner": "bear", "content": "S1"}]
RISK_OK = {"veto_active": True, "veto_reasons": ["证据不足"], "evidence_ids": ["S1"],
           "signed": True, "signed_by": "risk-officer-1"}
def chair(state="DEFER_DECISION"):
    return {"decision_state": state, "confidence": 0.5,
            "change_conditions": [{"indicator": "x", "source": "y", "horizon": "1Q"}]}
def init_veto(p, fund="TEST01"):
    auth = veto_state.register_authorization(p, {
        "authorization_id": "AUTH-INIT-" + os.path.basename(os.path.dirname(p)),
        "authorizer_id": "human-authorizer", "reviewer_id": "human-reviewer",
        "scope": "veto_state_init", "fund_code": fund,
        "issued_at": "2027-01-01T00:00:00+00:00"})
    veto_state.initialize_state(p, fund_code=fund, authorization=auth,
        signed_by="risk-officer-1", veto_active=True, veto_reasons=["证据不足"])
    return p

CLAIMS_Q = [{"claim_id": "C1", "text": "通过论点甲 B1", "evidence_ids": ["B1"]},
            {"claim_id": "C2", "text": SECRET, "evidence_ids": ["B99"], "core": False}]
def resp(raw=None, claims=None):
    raw = raw or {}
    r = {x: [{"text": raw.get(x, f"{x} report RAWMARK-{x}")}]
         for x in ("bull", "bear", "rebuttal")}
    ids = [c["claim_id"] for c in (claims if claims is not None else CLAIMS_Q)]
    r["audit"] = [{"text": "audit", "structured": {"claim_verdicts":
                   [{"claim_id": i, "verdict": "pass", "reason": "ok"} for i in ids]}}]
    r["risk"] = [{"text": "risk", "structured": RISK_OK}]
    r["chair"] = [{"text": "chair", "structured": chair()}]
    return r

class KwargsCaller:
    def __init__(self, responses):
        self.responses = {k: list(v) for k, v in responses.items()}; self.calls = []
    def __call__(self, role, prompt, package_text, **kwargs):
        self.calls.append({"role": role, "package_text": package_text, "kwargs": kwargs})
        r = self.responses[role].pop(0)
        return {"text": r.get("text", ""), "structured": r.get("structured"),
                "input_tokens": 1000, "output_tokens": 1000,
                "finish_reason": "stop", "model": "mock-model"}
class UnsupportedCaller:
    def __init__(self, responses):
        self.responses = {k: list(v) for k, v in responses.items()}; self.calls = []
    def __call__(self, role, prompt, package_text):
        self.calls.append({"role": role, "package_text": package_text})
        r = self.responses[role].pop(0)
        return {"text": r.get("text", ""), "structured": r.get("structured"),
                "input_tokens": 1000, "output_tokens": 1000,
                "finish_reason": "stop", "model": "mock-model"}

def _charge_worker(store, q):
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    from common import load_config as lc
    from ledger import Ledger as L
    led = L(lc(), "RUN-CHILD", store_path=store, research_key="TEST01:live")
    led.charge("bear", model="m", input_tokens=1000, output_tokens=10000,
               finish_reason="stop", peak=False)
    q.put("done")

class Fix3(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(); self.n = 0
    def run_it(self, caller, claims=None):
        self.n += 1
        sub = os.path.join(self.d, f"r{self.n}"); os.makedirs(sub)
        return run_research(fund_code="TEST01", fund_name="t", cutoff_date="2026-12-31",
            materials=MATS, evidence_index=EV,
            claims=claims if claims is not None else CLAIMS_Q,
            veto_state_path=init_veto(os.path.join(sub, "v.json")), caller=caller)
    @staticmethod
    def inputs(caller, role):
        return [c["package_text"] for c in caller.calls if c["role"] == role]

    # ---- F1 ----
    def _f1_case(self, no, raw_role):
        raw = {raw_role: f"{raw_role}原文含{SECRET} RAWMARK-{raw_role}"}
        caller = MockCaller(resp(raw))
        out = self.run_it(caller)
        risk_in = self.inputs(caller, "risk"); chair_in = self.inputs(caller, "chair")
        ok = out["status"] == "COMPLETED" and len(risk_in) == 1 and len(chair_in) == 1 \
            and SECRET not in risk_in[0] and SECRET not in chair_in[0] \
            and "RAWMARK" not in risk_in[0] and "RAWMARK" not in chair_in[0] \
            and "通过论点甲" in risk_in[0] and "通过论点甲" in chair_in[0]
        record(no, f"隔离论点在{raw_role}原始报告不进Risk/Chair",
               f"{raw_role} raw text contains quarantined claim text",
               "COMPLETED; actual risk+chair inputs contain passed claim only, no secret/raw",
               {"status": out["status"], "secret_in_risk": SECRET in risk_in[0] if risk_in else None,
                "secret_in_chair": SECRET in chair_in[0] if chair_in else None}, ok,
               ["scripts/run_research.py", "scripts/audit_citations.py"])
        self.assertTrue(ok)
    def testR1_quarantined_in_bull_raw(self): self._f1_case("R1", "bull")
    def testR2_quarantined_in_bear_raw(self): self._f1_case("R2", "bear")
    def testR3_quarantined_in_rebuttal_raw(self): self._f1_case("R3", "rebuttal")
    def testR4_rewrite_not_into_risk(self):
        raw = {"rebuttal": f"摘要改写转述:{SECRET}的同义说法 REWRITEMARK"}
        caller = MockCaller(resp(raw)); out = self.run_it(caller)
        risk_in = self.inputs(caller, "risk")[0]
        ok = out["status"] == "COMPLETED" and SECRET not in risk_in \
            and "REWRITEMARK" not in risk_in and "摘要改写" not in risk_in
        record("R4", "隔离论点摘要改写不进Risk", "rebuttal summary/rewrite of quarantined claim",
               "actual risk input has no secret/rewrite text",
               {"status": out["status"], "rewrite_in_risk": "REWRITEMARK" in risk_in}, ok,
               ["scripts/run_research.py", "scripts/audit_citations.py"])
        self.assertTrue(ok)
    def testR5_rewrite_not_into_chair(self):
        raw = {"bull": f"摘要:{SECRET} REWRITEMARK", "bear": f"改写:{SECRET}",
               "rebuttal": f"转述:{SECRET} REWRITEMARK"}
        caller = MockCaller(resp(raw)); out = self.run_it(caller)
        chair_in = self.inputs(caller, "chair")[0]
        ok = out["status"] == "COMPLETED" and SECRET not in chair_in \
            and "REWRITEMARK" not in chair_in
        record("R5", "隔离论点摘要改写不进Chair", "all raw reports carry rewrite of quarantined claim",
               "actual chair input has no secret/rewrite text",
               {"status": out["status"], "rewrite_in_chair": "REWRITEMARK" in chair_in}, ok,
               ["scripts/run_research.py", "scripts/audit_citations.py"])
        self.assertTrue(ok)
    def testR6_risk_input_mapping_no_raw(self):
        caller = MockCaller(resp({"bull": f"C2 {SECRET}"})); out = self.run_it(caller)
        data = json.loads(self.inputs(caller, "risk")[0])
        di = data["audited_decision_input"]
        mapping = {m["claim_id"]: m for m in di["claim_mapping"]}
        ok = out["status"] == "COMPLETED" and di["raw_reports_included"] is False \
            and mapping["C2"]["audit_status"] == "quarantined" \
            and "bull" in mapping["C2"]["source_reports"] \
            and SECRET not in json.dumps(mapping, ensure_ascii=False) \
            and [c["claim_id"] for c in di["claims"]] == ["C1"] \
            and "bull_opening" not in data and "rebuttal" not in data
        record("R6", "Risk完整输入:映射可追溯且无原文", "inspect actual risk package_text JSON",
               "mapping C2 quarantined source=bull no text; claims=[C1]; no raw keys",
               {"mapping": mapping, "keys": sorted(data)}, ok,
               ["scripts/run_research.py", "scripts/audit_citations.py"])
        self.assertTrue(ok)
    def testR7_chair_input_no_raw(self):
        caller = MockCaller(resp()); out = self.run_it(caller)
        data = json.loads(self.inputs(caller, "chair")[0])
        ok = out["status"] == "COMPLETED" \
            and set(data) == {"audited_decision_input", "risk_decision"} \
            and data["audited_decision_input"]["raw_reports_included"] is False
        record("R7", "Chair完整输入无未经审核隔离论点/原文", "inspect actual chair package_text JSON",
               "only audited_decision_input + signed risk_decision",
               {"keys": sorted(data)}, ok,
               ["scripts/run_research.py", "scripts/audit_citations.py"])
        self.assertTrue(ok)
    def testR8_unreliable_separation_blocked(self):
        claims = [{"claim_id": "C1", "text": f"通过论点含{SECRET} B1",
                   "evidence_ids": ["B1"]},
                  {"claim_id": "C2", "text": SECRET, "evidence_ids": ["B99"],
                   "core": False}]
        caller = MockCaller(resp(claims=claims)); out = self.run_it(caller, claims)
        roles = [c["role"] for c in caller.calls]
        ok = out["status"] == "BLOCKED" and out["decision"] is None \
            and "risk" not in roles and "chair" not in roles \
            and "separation unreliable" in out["blocked_reason"]
        record("R8", "无法可靠过滤时BLOCKED", "passed claim text embeds quarantined claim text",
               "BLOCKED, risk/chair not called",
               {"status": out["status"], "roles": roles, "reason": out["blocked_reason"]},
               ok, ["scripts/run_research.py", "scripts/audit_citations.py"])
        self.assertTrue(ok)

    # ---- F2 ----
    def _f2_case(self, no, name, claims):
        caller = MockCaller(resp(claims=claims)); out = self.run_it(caller, claims)
        roles = [c["role"] for c in caller.calls]
        ok = out["status"] == "BLOCKED" and out["decision"] is None \
            and out.get("evidence_insufficient") is True \
            and bool(out.get("evidence_insufficient_reason")) \
            and "risk" not in roles and "chair" not in roles
        record(no, name, f"claims={claims}", "BLOCKED evidence-insufficient, risk/chair not called",
               {"status": out["status"], "roles": roles,
                "reason": out.get("evidence_insufficient_reason")}, ok,
               ["scripts/audit_citations.py", "scripts/run_research.py"])
        self.assertTrue(ok)
    def testS1_claims_empty(self): self._f2_case("S1", "claims为空BLOCKED", [])
    def testS2_core_ids_empty(self):
        self._f2_case("S2", "core_ids为空BLOCKED",
                      [{"claim_id": "C1", "text": "非核心 B1", "evidence_ids": ["B1"],
                        "core": False}])
    def testS3_all_core_false(self):
        self._f2_case("S3", "全部core=False BLOCKED",
                      [{"claim_id": "C1", "text": "非核心甲 B1", "evidence_ids": ["B1"], "core": False},
                       {"claim_id": "C2", "text": "非核心乙 S1", "evidence_ids": ["S1"], "core": False}])
    def testS4_all_core_quarantined(self):
        self._f2_case("S4", "全部核心隔离BLOCKED",
                      [{"claim_id": "C1", "text": "坏论点 B99", "evidence_ids": ["B99"]}])
    def testS5_audit_result_empty(self):
        claims = [{"claim_id": "C1", "text": "x B1", "evidence_ids": ["B1"]}]
        reason = evidence_insufficient_reason({"passed": [], "quarantined": []}, claims)
        ok = reason is not None and all_core_quarantined({"passed": [], "quarantined": []}, claims)
        record("S5", "审计结果为空BLOCKED(函数级)", "audit_result passed=[] quarantined=[]",
               "insufficient reason non-empty, all_core_quarantined True",
               {"reason": reason}, ok, ["scripts/audit_citations.py"])
        self.assertTrue(ok)
    def testS6_no_valid_core(self):
        self._f2_case("S6", "无有效核心(核心隔离+非核心通过)BLOCKED",
                      [{"claim_id": "C1", "text": "核心坏 B99", "evidence_ids": ["B99"]},
                       {"claim_id": "C2", "text": "非核心好 B1", "evidence_ids": ["B1"],
                        "core": False}])

    # ---- F3 ----
    def testT1_explicit_caller(self):
        caller = MockCaller(resp()); out = self.run_it(caller)
        b = out["provider_call_boundary"]
        ok = caller_max_tokens_support(caller) == "explicit" \
            and all(c["max_output_tokens"] == 8000 for c in caller.calls) \
            and b["passed_to_caller"] is True \
            and b["provider_server_enforcement_verified"] is False
        record("T1", "显式max_output_tokens调用器实际收到参数", "MockCaller explicit param",
               "every call max_output_tokens=8000; server enforcement unverified",
               {"calls": len(caller.calls), "boundary": b}, ok,
               ["scripts/run_research.py"])
        self.assertTrue(ok)
    def testT2_kwargs_caller(self):
        caller = KwargsCaller(resp()); out = self.run_it(caller)
        b = out["provider_call_boundary"]
        ok = caller_max_tokens_support(caller) == "var_keyword" \
            and out["status"] == "COMPLETED" \
            and all(c["kwargs"].get("max_output_tokens") == 8000 for c in caller.calls) \
            and b["caller_support"] == "var_keyword" and b["passed_to_caller"] is True
        record("T2", "**kwargs调用器实际收到max_output_tokens", "caller(prompt,**kwargs)",
               "every call kwargs max_output_tokens=8000",
               {"calls": [c["kwargs"] for c in caller.calls], "boundary": b}, ok,
               ["scripts/run_research.py"])
        self.assertTrue(ok)
    def testT3_unsupported_caller(self):
        caller = UnsupportedCaller(resp()); out = self.run_it(caller)
        b = out["provider_call_boundary"]
        ok = caller_max_tokens_support(caller) == "unsupported" \
            and out["status"] == "COMPLETED" \
            and b["passed_to_caller"] is False \
            and b["call_layer_limit_effective"] is False \
            and "NOT effective" in b["note"]
        record("T3", "不支持参数调用器明确记录限制未生效", "caller(role,prompt,package) only",
               "run completes; boundary records unsupported/not-effective, not hard limit",
               {"boundary": b}, ok, ["scripts/run_research.py"])
        self.assertTrue(ok)

    # ---- F4 ----
    def testU1_two_instances_alternate_live_reads(self):
        store = os.path.join(self.d, "budget.json"); cfg = load_config()
        a = Ledger(cfg, "RUN-A", store_path=store, research_key="TEST01:live")
        b = Ledger(cfg, "RUN-B", store_path=store, research_key="TEST01:live")
        a.charge("bull", model="m", input_tokens=1000, output_tokens=10000,
                 finish_reason="stop", peak=False)  # 0.041
        cached_before = b.cached_total_spent
        ok1 = abs(b.total_spent - 0.041) < 1e-9 and abs(b.role_spent["bull"] - 0.041) < 1e-9 \
            and len(b.entries) == 1 and "RUN-A" in b.run_ids
        b.charge("bear", model="m", input_tokens=1000, output_tokens=10000,
                 finish_reason="stop", peak=False)
        ok2 = abs(a.total_spent - 0.082) < 1e-9 and abs(a.role_spent["bear"] - 0.041) < 1e-9 \
            and len(a.entries) == 2 and "RUN-B" in a.run_ids \
            and a.reservations == {}
        # reverse once more
        a.charge("bull", model="m", input_tokens=1000, output_tokens=1000,
                 finish_reason="stop", peak=False)  # +0.005
        ok3 = abs(b.total_spent - 0.087) < 1e-9 and len(b.entries) == 3
        ok = ok1 and ok2 and ok3
        record("U1", "两Ledger实例交替读写公开属性实时一致",
               "A charge -> B read; B charge -> A read; A charge -> B read",
               "total/role/entries/run_ids/reservations always latest persisted",
               {"cached_b_before_live_read": cached_before, "b_total": b.total_spent,
                "entries": len(b.entries)}, ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testU2_cross_process_live_read(self):
        store = os.path.join(self.d, "budget2.json"); cfg = load_config()
        a = Ledger(cfg, "RUN-PARENT", store_path=store, research_key="TEST01:live")
        before = a.total_spent
        q = mp.Queue(); p = mp.Process(target=_charge_worker, args=(store, q))
        p.start(); msg = q.get(timeout=30); p.join(30)
        ok = p.exitcode == 0 and msg == "done" and before == 0.0 \
            and abs(a.total_spent - 0.041) < 1e-9 \
            and abs(a.role_spent["bear"] - 0.041) < 1e-9 \
            and len(a.entries) == 1 and "RUN-CHILD" in a.run_ids
        record("U2", "跨进程更新后旧实例公开读取最新账本",
               "parent instance created before child process charges bear 0.041",
               "parent total/role/entries/run_ids reflect child commit",
               {"before": before, "after": a.total_spent, "run_ids": a.run_ids}, ok,
               ["scripts/ledger.py"])
        self.assertTrue(ok)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Fix3)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    out_dir = os.path.join(SKILL, "tests", "results"); os.makedirs(out_dir, exist_ok=True)
    passed = sum(1 for r in RESULTS if r["passed"])
    with open(os.path.join(out_dir, "stage3-fix3-test-results.json"), "w", encoding="utf-8") as f:
        json.dump({"fix3_passed": passed, "fix3_total": len(RESULTS),
                   "unittest_run": result.testsRun,
                   "unittest_failures": len(result.failures),
                   "unittest_errors": len(result.errors),
                   "unittest_skipped": len(result.skipped),
                   "unittest_ok": result.wasSuccessful(), "results": RESULTS},
                  f, ensure_ascii=False, indent=2)
    print(f"FIX3: {passed}/{len(RESULTS)} passed")
    sys.exit(0 if result.wasSuccessful() and passed == len(RESULTS) else 1)
