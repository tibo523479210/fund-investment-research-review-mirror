#!/usr/bin/env python3
"""Stage3 supplementary-fix tests: ledger concurrency, authorization expiry,
all-core-quarantined block, provider-call boundary. Simulated data only.
Writes tests/results/stage3-fix2-test-results.json."""
import datetime, json, multiprocessing as mp, os, sys, tempfile, unittest
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL, "scripts"))
from common import load_config
import veto_state
from veto_state import VetoStateError
from ledger import Ledger, BudgetExceeded
from run_research import run_research, MockCaller, StageFailure

RESULTS = []
def record(no, name, inp, expected, actual, passed, files):
    RESULTS.append({"test_no": no, "name": name, "input": inp, "expected": expected,
                    "actual": actual, "passed": bool(passed), "program_files": files})

def _reserve_worker(store, role, est_out, barrier, q):
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    from common import load_config as lc
    from ledger import Ledger as L, BudgetExceeded as BE
    led = L(lc(), f"RUN-{role}-{os.getpid()}", store_path=store, research_key="TEST01:conc")
    barrier.wait(timeout=20)
    try:
        rid = led.reserve(role, 1000, est_out, peak=False); q.put(("ok", role, rid))
    except BE as e:
        q.put(("denied", role, str(e)[:120]))

def _settle_worker(store, rid, role, q):
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    from common import load_config as lc
    from ledger import Ledger as L
    led = L(lc(), f"RUN-SETTLE-{role}", store_path=store, research_key="TEST01:conc")
    e = led.settle(rid, role, model="m", input_tokens=1000, output_tokens=10000,
                   finish_reason="stop", peak=False)
    q.put(("settled", role, e["cost_cny"]))

def _crash_worker(store, q):
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    from common import load_config as lc
    from ledger import Ledger as L
    led = L(lc(), "RUN-CRASH", store_path=store, research_key="TEST01:conc")
    rid = led.reserve("bull", 1000, 10000, peak=False)
    q.put(rid); q.close(); q.join_thread()
    os._exit(3)  # abnormal exit: reservation never settled/released

def chair(state): return {"decision_state": state, "confidence": 0.5,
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
def resp(bull_resp=None):
    r = {x: [{"text": f"{x} report"}] for x in ("bear", "rebuttal")}
    r["bull"] = [bull_resp or {"text": "bull report"}]
    r["audit"] = [{"text": "audit", "structured": {"claim_verdicts":
                   [{"claim_id": "C1", "verdict": "pass", "reason": "ok"}]}}]
    r["risk"] = [{"text": "risk", "structured": RISK_OK}]
    r["chair"] = [{"text": "chair", "structured": chair("DEFER_DECISION")}]
    return r
FUTURE = "2099-01-01T00:00:00+00:00"

class Fix2(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp()
    def store(self): return os.path.join(self.d, "budget.json")
    def run_it(self, caller, claims=None):
        return run_research(fund_code="TEST01", fund_name="t", cutoff_date="2026-12-31",
            materials=MATS, evidence_index=EV,
            claims=claims or [{"claim_id": "C1", "text": "ok B1", "evidence_ids": ["B1"]}],
            veto_state_path=init_veto(os.path.join(self.d, "v.json")), caller=caller)

    # ---- ledger concurrency ----
    def testN1_concurrent_reserve_same_remaining(self):
        store = self.store(); barrier = mp.Barrier(2); q = mp.Queue()
        # each est = 0.001+0.120=0.121 > half of bull limit 0.20: only one wins
        ps = [mp.Process(target=_reserve_worker, args=(store, "bull", 30000, barrier, q))
              for _ in range(2)]
        [p.start() for p in ps]; [p.join(30) for p in ps]
        outs = [q.get() for _ in range(2)]
        led = Ledger(load_config(), "RUN-CHECK", store_path=store, research_key="TEST01:conc")
        ok = sorted(o[0] for o in outs) == ["denied", "ok"] \
            and len(led.summary()["active_reservations"]) == 1
        record("N1", "两进程同时申请剩余预算", "2 procs reserve bull est0.121 vs limit0.20",
               "exactly one ok, one denied, one persisted reservation", outs, ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testN2_concurrent_settle_no_loss(self):
        store = self.store(); cfg = load_config()
        led = Ledger(cfg, "RUN-P", store_path=store, research_key="TEST01:conc")
        r1 = led.reserve("bull", 1000, 10000, peak=False); r2 = led.reserve("bear", 1000, 10000, peak=False)
        q = mp.Queue()
        ps = [mp.Process(target=_settle_worker, args=(store, r, role, q))
              for r, role in ((r1, "bull"), (r2, "bear"))]
        [p.start() for p in ps]; [p.join(30) for p in ps]
        outs = [q.get() for _ in range(2)]
        s = Ledger(cfg, "RUN-C", store_path=store, research_key="TEST01:conc").summary()
        ok = len(s["entries"]) == 2 and abs(s["total_spent_cny"] - 0.082) < 1e-9 \
            and not s["active_reservations"] and all(p.exitcode == 0 for p in ps)
        record("N2", "两进程同时结算不丢记录", "concurrent settle bull+bear 0.041 each",
               "2 entries, total 0.082, no reservations left",
               {"outs": outs, "total": s["total_spent_cny"], "entries": len(s["entries"])},
               ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testN3_crash_orphan_recovery_and_release(self):
        store = self.store(); q = mp.Queue()
        p = mp.Process(target=_crash_worker, args=(store, q)); p.start(); p.join(30)
        rid = q.get()
        led = Ledger(load_config(), "RUN-NEW", store_path=store, research_key="TEST01:conc")
        s = led.summary(); res = s["active_reservations"].get(rid, {})
        rem_before = led.remaining("bull")
        led.release_reservation(rid, reason="orphan reconciled in test")
        rem_after = led.remaining("bull")
        hist = [h["event"] for h in led.summary()["reservation_history"]]
        ok = p.exitcode == 3 and res.get("status") == "orphaned" \
            and abs(rem_before - (0.20 - 0.041)) < 1e-9 and abs(rem_after - 0.20) < 1e-9 \
            and "orphaned_detected" in hist and "released" in hist
        record("N3", "预留后异常退出+新进程恢复挂账+显式释放",
               "child reserves 0.041 then os._exit(3)",
               "orphaned still occupies; explicit release restores; history kept",
               {"exitcode": p.exitcode, "status": res.get("status"),
                "remaining_before": rem_before, "remaining_after": rem_after, "history": hist},
               ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testN4_orphan_ttl_sweep(self):
        store = self.store(); q = mp.Queue()
        p = mp.Process(target=_crash_worker, args=(store, q)); p.start(); p.join(30)
        rid = q.get()
        led = Ledger(load_config(), "RUN-NEW", store_path=store, research_key="TEST01:conc")
        freed_early = led.sweep_expired_reservations()  # within TTL: must NOT free
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=7200)
        freed = led.sweep_expired_reservations(now=later)
        ok = freed_early == [] and freed == [rid] and abs(led.remaining("bull") - 0.20) < 1e-9
        record("N4", "孤儿预留TTL过期释放(未到期不释放)", "sweep now vs sweep +7200s (TTL3600)",
               "no early free; TTL sweep frees and records",
               {"freed_early": freed_early, "freed": freed}, ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testN5_stale_snapshot_and_shared_roles(self):
        store = self.store(); cfg = load_config()
        a = Ledger(cfg, "RUN-A", store_path=store, research_key="TEST01:conc")
        b = Ledger(cfg, "RUN-B", store_path=store, research_key="TEST01:conc")  # stale snapshot
        a.reserve("bull", 1000, 30000, peak=False)  # 0.121
        acts = []
        try:
            b.reserve("bull", 1000, 30000, peak=False); acts.append("stale reserve allowed (BAD)")
        except BudgetExceeded: acts.append("stale-snapshot reserve denied")
        b.reserve("bear", 1000, 30000, peak=False)  # different role, shared global
        s = b.summary()
        ok = acts == ["stale-snapshot reserve denied"] \
            and len(s["active_reservations"]) == 2 \
            and abs(b.remaining() - (1.0 - 0.242)) < 1e-9
        record("N5", "过期快照不可覆盖+不同角色共用同一研究预算",
               "instance B created before A reserves; B retries bull, then bear",
               "bull denied from fresh store; bear ok; global remaining 0.758",
               {"acts": acts, "global_remaining": b.remaining(),
                "reservations": len(s["active_reservations"])}, ok, ["scripts/ledger.py"])
        self.assertTrue(ok)
    def testN6_final_ledger_integrity(self):
        store = self.store(); barrier = mp.Barrier(2); q = mp.Queue()
        ps = [mp.Process(target=_reserve_worker, args=(store, r, 10000, barrier, q))
              for r in ("bull", "bear")]
        [p.start() for p in ps]; [p.join(30) for p in ps]
        outs = [q.get() for _ in range(2)]
        led = Ledger(load_config(), "RUN-F", store_path=store, research_key="TEST01:conc")
        for rid, r in list(led.summary()["active_reservations"].items()):
            led.settle(rid, r["role"], model="m", input_tokens=1000,
                       output_tokens=10000, finish_reason="stop", peak=False)
        s = led.summary()
        entry_sum = round(sum(e["cost_cny"] for e in s["entries"]), 6)
        ok = all(o[0] == "ok" for o in outs) and len(s["entries"]) == 2 \
            and entry_sum == s["total_spent_cny"] and s["total_spent_cny"] <= 1.0 \
            and not s["active_reservations"]
        record("N6", "并发后最终账本完整无超额", "2 procs reserve different roles, then settle all",
               "entries sum == total_spent, <=1.0, nothing lost",
               {"outs": [o[0] for o in outs], "entry_sum": entry_sum,
                "total": s["total_spent_cny"]}, ok, ["scripts/ledger.py"])
        self.assertTrue(ok)

    # ---- authorization ----
    def _release_auth(self, p, **over):
        cur = veto_state.current_veto(p)["veto_id"]
        auth = {"authorization_id": "AUTH-REL-X", "authorizer_id": "human-authorizer",
                "reviewer_id": "human-reviewer", "scope": "veto_release",
                "fund_code": "TEST01", "target_veto_id": cur,
                "issued_at": "2027-01-01T00:00:00+00:00", "expires_at": FUTURE}
        auth.update(over); return auth
    def _try_release(self, p, auth, reviewer="human-reviewer"):
        veto_state.append_decision(p, fund_code="TEST01", veto_active=False,
            veto_reasons=["x"], evidence_ids=[], run_id="R", signed=True,
            signed_by="risk-officer-1", action="release",
            authorization=auth, reviewer=reviewer)
    def testO1_missing_expires(self):
        p = init_veto(os.path.join(self.d, "v.json")); acts = []
        auth = self._release_auth(p); del auth["expires_at"]
        try:
            veto_state.register_authorization(p, auth); acts.append("register allowed (BAD)")
        except VetoStateError as e: acts.append(f"register denied: {e}")
        # hand-crafted registry entry without expires_at must also block at verify
        auth2 = self._release_auth(p, authorization_id="AUTH-REL-Y"); del auth2["expires_at"]
        auth2["content_hash"] = veto_state.authorization_content_hash(auth2)
        rp = p + ".authorizations.json"; reg = json.load(open(rp))
        reg["authorizations"].append(auth2); json.dump(reg, open(rp, "w"))
        try:
            self._try_release(p, auth2); acts.append("release allowed (BAD)")
        except PermissionError as e: acts.append(f"release denied: {e}")
        ok = all("denied" in a for a in acts) and veto_state.current_veto(p)["veto_active"]
        record("O1", "veto_release缺expires_at阻断", "register w/o expires + forged registry w/o expires",
               "both denied, veto stays", acts, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testO2_expired_authorization(self):
        p = init_veto(os.path.join(self.d, "v.json")); acts = []
        auth = self._release_auth(p, issued_at="2020-01-01T00:00:00+00:00",
                                  expires_at="2020-06-01T00:00:00+00:00")
        try:
            reg = veto_state.register_authorization(p, auth)
            self._try_release(p, reg); acts.append("expired release allowed (BAD)")
        except (VetoStateError, PermissionError) as e: acts.append(f"denied: {e}")
        ok = acts[0].startswith("denied") and veto_state.current_veto(p)["veto_active"]
        record("O2", "过期授权阻断", "expires_at in the past", "denied, veto stays",
               acts, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testO3_repeat_use(self):
        p = init_veto(os.path.join(self.d, "v.json"))
        auth = veto_state.register_authorization(p, self._release_auth(p))
        self._try_release(p, auth)
        veto_state.append_decision(p, fund_code="TEST01", veto_active=True,
            veto_reasons=["new veto"], evidence_ids=[], run_id="R2", signed=True,
            signed_by="risk-officer-1")
        try:
            self._try_release(p, auth); ok, act = False, "second use allowed (BAD)"
        except PermissionError as e: ok, act = "single-use" in str(e), str(e)
        ok = ok and veto_state.current_veto(p)["veto_active"]
        record("O3", "授权重复使用阻断(单次)", "release ok, re-veto, reuse same authorization",
               "denied single-use, veto stays", act, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testO4_wrong_reviewer(self):
        p = init_veto(os.path.join(self.d, "v.json"))
        auth = veto_state.register_authorization(p, self._release_auth(p))
        try:
            self._try_release(p, auth, reviewer="someone-else"); ok, act = False, "allowed (BAD)"
        except PermissionError as e: ok, act = True, str(e)
        ok = ok and veto_state.current_veto(p)["veto_active"]
        record("O4", "错误审核者阻断", "reviewer != registered reviewer_id",
               "denied, veto stays", act, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)
    def testO5_wrong_target_and_same_person(self):
        p = init_veto(os.path.join(self.d, "v.json")); acts = []
        auth = veto_state.register_authorization(
            p, self._release_auth(p, target_veto_id="VETO-TEST01-999"))
        try:
            self._try_release(p, auth); acts.append("wrong target allowed (BAD)")
        except PermissionError as e: acts.append(f"denied: {e}")
        try:
            veto_state.register_authorization(p, self._release_auth(
                p, authorization_id="AUTH-REL-Z", reviewer_id="human-authorizer"))
            acts.append("authorizer==reviewer allowed (BAD)")
        except VetoStateError as e: acts.append(f"denied: {e}")
        ok = all(a.startswith("denied") for a in acts) and veto_state.current_veto(p)["veto_active"]
        record("O5", "错误目标否决+授权者=审核者阻断",
               "target_veto_id mismatch; authorizer_id==reviewer_id",
               "both denied, veto stays", acts, ok, ["scripts/veto_state.py"])
        self.assertTrue(ok)

    # ---- all quarantined / provider boundary ----
    def testP_all_core_quarantined_program_audit(self):
        caller = MockCaller(resp())
        out = self.run_it(caller, claims=[{"claim_id": "C1", "text": "bad B9",
                                           "evidence_ids": ["B9"]}])
        roles = [c["role"] for c in caller.calls]
        ok = out["status"] == "BLOCKED" and out["decision"] is None \
            and out.get("evidence_insufficient") is True \
            and out["audit"]["quarantined"][0]["claim_id"] == "C1" \
            and "chair" not in roles and "risk" not in roles
        record("P", "全部核心论点隔离(程序审计)BLOCKED",
               "sole core claim cites unknown evidence",
               "BLOCKED evidence-insufficient, no chair/risk, audit kept",
               {"status": out["status"], "roles": roles, "audit": out["audit"]},
               ok, ["scripts/audit_citations.py", "scripts/run_research.py"])
        self.assertTrue(ok)
    def testQ1_output_over_max_tokens(self):
        caller = MockCaller(resp(bull_resp={"text": "x", "input_tokens": 1000,
                                            "output_tokens": 9000}))
        try:
            self.run_it(caller); ok, act = False, "run proceeded (BAD)"
        except StageFailure as e: ok, act = "max_output_tokens" in str(e), str(e)
        ok = ok and [c["role"] for c in caller.calls] == ["bull"] \
            and caller.calls[0]["max_output_tokens"] == 8000
        record("Q1", "实际输出超max_output_tokens停后续",
               "bull returns 9000 output tokens, cap 8000 passed to caller",
               "StageFailure, cost settled, no further calls",
               {"error": act, "calls": [c["role"] for c in caller.calls]},
               ok, ["scripts/run_research.py", "scripts/ledger.py"])
        self.assertTrue(ok)
    def testQ2_actual_cost_over_reservation(self):
        caller = MockCaller(resp(bull_resp={"text": "x", "input_tokens": 100000,
                                            "output_tokens": 1000}))
        try:
            self.run_it(caller); ok, act = False, "run proceeded (BAD)"
        except StageFailure as e: ok, act = "exceeded reservation" in str(e), str(e)
        ok = ok and [c["role"] for c in caller.calls] == ["bull"]
        record("Q2", "实际计费超预留停后续", "bull actual input 100k tokens >> estimate",
               "StageFailure after recording actual, no further calls",
               {"error": act, "calls": [c["role"] for c in caller.calls]},
               ok, ["scripts/run_research.py", "scripts/ledger.py"])
        self.assertTrue(ok)
    def testQ3_provider_exception_held_not_free(self):
        class Boom:
            def __init__(self): self.calls = []
            def __call__(self, role, prompt, package_text, max_output_tokens=None):
                self.calls.append(role); raise TimeoutError("provider timeout")
        caller = Boom()
        try:
            self.run_it(caller); ok, act = False, "run proceeded (BAD)"
        except TimeoutError as e: ok, act = True, str(e)
        store = json.load(open(os.path.join(self.d, "budget-ledger.json")))
        rec = list(store.values())[0]; res = list(rec["reservations"].values())
        ok = ok and len(res) == 1 and res[0]["status"] == "held" and res[0]["amount"] > 0
        record("Q3", "Provider异常/超时预留挂账不默认免费",
               "caller raises TimeoutError on bull",
               "reservation held occupying budget, recorded",
               {"error": act, "reservations": res}, ok,
               ["scripts/run_research.py", "scripts/ledger.py"])
        self.assertTrue(ok)
    def testQ4_normal_run_max_tokens_passed(self):
        caller = MockCaller(resp())
        out = self.run_it(caller)
        ok = out["status"] == "COMPLETED" \
            and all(c["max_output_tokens"] == 8000 for c in caller.calls) \
            and not out["ledger"]["active_reservations"]
        record("Q4", "正常运行max_output_tokens传至调用层",
               "full mock nine-stage run",
               "COMPLETED, cap passed every call, no dangling reservations",
               {"status": out["status"], "calls": len(caller.calls),
                "spent": out["ledger"]["total_spent_cny"]},
               ok, ["scripts/run_research.py"])
        self.assertTrue(ok)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Fix2)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    out_dir = os.path.join(SKILL, "tests", "results"); os.makedirs(out_dir, exist_ok=True)
    passed = sum(1 for r in RESULTS if r["passed"])
    with open(os.path.join(out_dir, "stage3-fix2-test-results.json"), "w", encoding="utf-8") as f:
        json.dump({"supplementary2_passed": passed, "supplementary2_total": len(RESULTS),
                   "unittest_ok": result.wasSuccessful(), "results": RESULTS},
                  f, ensure_ascii=False, indent=2)
    print(f"SUPPLEMENTARY2: {passed}/{len(RESULTS)} passed")
    sys.exit(0 if result.wasSuccessful() and passed == len(RESULTS) else 1)
