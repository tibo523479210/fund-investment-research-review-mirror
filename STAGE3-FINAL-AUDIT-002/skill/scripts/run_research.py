#!/usr/bin/env python3
"""Nine-stage orchestrator. Injected caller only; no real API wiring here.
Fixes: pre-call budget reservation + persistent objective ledger; audit model
output merged (never discarded); signed must be explicit; missing veto state
-> BLOCKED, never auto-GENESIS; gate failure -> run BLOCKED, decision withheld.
fix4 F1: FULL Risk/Chair request (rendered prompt + package_text) scanned
before call; no real paths/filenames/read-instructions/placeholders in
prompt params; capture hashes recorded. F2 audit exception -> BLOCKED.
F3 three-state token boundary. fix3 F1: Risk/Chair receive ONLY program-assembled audited-passed claims +
filtered evidence + claim mapping; raw Bull/Bear/Rebuttal full texts (and
summaries/rewrites) are never passed, quarantined content cannot re-enter;
unreliable separation -> BLOCKED. F2: empty/no-core/all-quarantined ->
BLOCKED evidence-insufficient, Risk/Chair not called. F3: max_output_tokens
passed to explicit and **kwargs callers; unsupported recorded not-effective;
passing != provider server enforcement (unverified in mock)."""
import inspect, json, math, os, subprocess, sys, time, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (load_config, validate_schema, sha256_file, sha256_text,
    SKILL_DIR, parse_date_strict, normalize_fund_code, normalize_research_key)
from ledger import Ledger, BudgetExceeded
from isolation import build_package, IsolationFailure
from audit_citations import (audit_claims, merge_model_audit, build_chair_input,
    assert_no_quarantined, all_core_quarantined, evidence_insufficient_reason,
    build_decision_input, assert_no_quarantined_text, raw_text_audit_evidence,
    assert_full_request_isolated, QuarantineViolation)
import veto_state

class StageFailure(Exception): pass

class MockCaller:
    def __init__(self, responses):
        self.responses = {k: list(v) for k, v in responses.items()}; self.calls = []
    def __call__(self, role, prompt, package_text, max_output_tokens=None):
        self.calls.append({"role": role, "prompt": prompt,
                           "package_text": package_text,
                           "full_request": prompt + "\n" + package_text,
                           "max_output_tokens": max_output_tokens})
        if not self.responses.get(role):
            raise StageFailure(f"mock caller: no scripted response for {role}")
        r = self.responses[role].pop(0)
        return {"text": r.get("text", ""), "structured": r.get("structured"),
                "input_tokens": r.get("input_tokens", 1000),
                "output_tokens": r.get("output_tokens", 1000),
                "finish_reason": r.get("finish_reason", "stop"),
                "model": r.get("model", "mock-model")}

def caller_max_tokens_support(caller):
    """F3: classify caller: 'explicit' param, 'var_keyword' (**kwargs), or
    'unsupported'. First two MUST receive max_output_tokens; unsupported
    must be recorded as limit-not-effective, never reported as hard limit.
    Passing the parameter does NOT prove a real provider enforces it."""
    try:
        params = inspect.signature(caller).parameters
    except (TypeError, ValueError):
        return "unsupported"
    if "max_output_tokens" in params:
        return "explicit"
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return "var_keyword"
    return "unsupported"

def _prompt(role, params):
    with open(os.path.join(SKILL_DIR, "prompts", f"{role}.md"), encoding="utf-8") as f:
        text = f.read()
    for k, v in params.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text

def run_research(*, fund_code, fund_name, cutoff_date, materials, evidence_index,
                 claims, veto_state_path, caller, config=None, run_dir=None, peak=None,
                 research_objective=None, ledger_path=None, now_fn=None):
    config = config or load_config()
    run_id = f"RUN-{fund_code}-{uuid.uuid4().hex[:8]}"
    fund_code = normalize_fund_code(fund_code)
    cutoff = parse_date_strict(cutoff_date, "cutoff_date")
    research_key = normalize_research_key(
        research_objective or f"{fund_code}:{cutoff_date}",
        aliases=(config.get("research_identity") or {}).get("aliases"))
    if ledger_path is None:
        ledger_path = os.path.join(os.path.dirname(os.path.abspath(veto_state_path)),
                                   "budget-ledger.json")
    ledger = Ledger(config, run_id, store_path=ledger_path, research_key=research_key, now_fn=now_fn)
    log = []; call_boundary = {}; request_capture = {}
    def stage(name, detail=""): log.append({"stage": name, "detail": detail, "run_id": run_id})
    def blocked(reason, verdict=None, extra=None):
        result = {"run_id": run_id, "fund_code": fund_code, "status": "BLOCKED",
                  "deliverable": False, "decision": None,
                  "chair_decision_withheld": True, "blocked_reason": reason,
                  "gate_verdict": verdict, "ledger": ledger.summary(), "stage_log": log,
                  "provider_call_boundary": call_boundary,
                  "request_capture": request_capture}
        if extra: result.update(extra)
        if run_dir:
            os.makedirs(run_dir, exist_ok=True)
            with open(os.path.join(run_dir, "run-result.json"), "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        return result
    # Precondition: veto state must already exist (authorized init). Missing/
    # corrupt/anchor mismatch -> BLOCKED before any model call, no auto-init.
    try:
        history = veto_state.load_state(veto_state_path)
    except veto_state.VetoStateError as e:
        stage("0_veto_state_precheck", str(e))
        return blocked(f"veto state precondition failed: {e}")
    stage("0_veto_state_precheck", f"records={len(history['records'])} active={history['records'][-1]['veto_active']}")
    params = {"fund_code": fund_code, "fund_name": fund_name, "cutoff_date": cutoff_date,
              "run_id": run_id, "model_name": config["model"]["name"],
              "connector_ref": config["model"]["connector_ref"],
              "global_budget_cny": ledger.total_limit,
              "input_common_data": "package:common", "input_evidence_bull": "package:bull",
              "input_evidence_bear": "package:bear", "input_bull_opening": "bull_opening",
              "input_bear_opening": "bear_opening", "input_rebuttal": "rebuttal",
              "input_audit": "audit", "input_evidence_index": "evidence_index",
              "input_risk_decision": "audited_package:risk_decision_signed",
              # fix4 F1: NEVER inject real filesystem paths/filenames into
              # prompts; opaque labels only, content arrives via package.
              "input_veto_state": "audited_package:history_veto_state",
              "output_path": "orchestrator_managed_output"}
    max_out = int(config["model"].get("max_output_tokens", 8000))
    support = caller_max_tokens_support(caller)
    # fix4 F3: three DISTINCT states. passed_to_caller (program->caller)
    # != forwarded_to_provider (caller->provider, unverified without real
    # wiring) != provider_server_enforcement_verified (server honours cap;
    # false until a real provider is connected and verified in stage 4).
    # call_layer_limit_effective kept for compat; it is NOT server evidence.
    call_boundary.update({"max_output_tokens": max_out, "caller_support": support,
        "passed_to_caller": support in ("explicit", "var_keyword"),
        "forwarded_to_provider": "unverified",
        "provider_server_enforcement_verified": False,
        "call_layer_limit_effective": support in ("explicit", "var_keyword"),
        "mock_validation_boundary": ("Mock tests prove only that the program "
            "passes max_output_tokens to the caller; they do NOT prove the "
            "caller forwards it or that any provider server enforces it."),
        "note": ("parameter passed to caller; forwarding to provider "
                 "unverified; provider server-side enforcement NOT verified "
                 "(no real provider connected)" if support != "unsupported" else
                 "caller does not support max_output_tokens; "
                 "passed_to_caller=false; output-token limit NOT effective, "
                 "not a hard limit; forwarded_to_provider=unverified; "
                 "provider_server_enforcement_verified=false")})
    stage("0b_provider_call_boundary", json.dumps(call_boundary, ensure_ascii=False))
    def call(role, package_text, isolation_audit=None):
        prompt = _prompt(role, {**params, "role_budget_cny": ledger.role_limits[role]})
        if isolation_audit is not None:
            # fix4 F1: scan ACTUAL complete request (prompt+package) BEFORE
            # budget reservation and BEFORE caller invocation.
            full_request = prompt + "\n" + package_text
            forbidden = [veto_state_path, os.path.abspath(veto_state_path),
                         run_dir, os.path.abspath(run_dir) if run_dir else None,
                         "bull_opening", "bear_opening"]
            # opaque labels containing those words are entrances in name only;
            # templates no longer reference them for risk/chair (see prompts).
            assert_full_request_isolated(full_request, isolation_audit,
                                         forbidden_strings=forbidden)
            request_capture[role] = {
                "prompt_sha256": sha256_text(prompt),
                "package_sha256": sha256_text(package_text),
                "full_request_sha256": sha256_text(full_request),
                "full_request_chars": len(full_request),
                "isolation_scan": "passed",
                "scan_scope": "rendered prompt + package_text (complete request)"}
            stage(f"isolation_scan_{role}",
                  f"full_request_sha256={request_capture[role]['full_request_sha256'][:16]}")
        for attempt in (1, 2):
            # fix5 F5-2: conservative input estimate (1 char ~= 1 token
            # upper bound for CJK) so reservation covers actual billing.
            est_in = max(1, len(prompt + package_text))
            try:
                rid = ledger.reserve(role, est_in, max_out, peak=peak)  # BEFORE calling
            except BudgetExceeded as e:
                ledger.failures.append({"role": role, "attempt": attempt, "reason": str(e)})
                raise StageFailure(str(e))
            t0 = time.time()
            try:
                # F3: explicit param AND **kwargs callers both receive the
                # cap; unsupported callers recorded above as not-effective.
                if support in ("explicit", "var_keyword"):
                    resp = caller(role, prompt, package_text, max_output_tokens=max_out)
                else:
                    resp = caller(role, prompt, package_text)
            except Exception as e:
                # Provider error/timeout: usage unknown, never assume free.
                # Reservation stays HELD occupying budget until reconciled.
                ledger.hold_reservation(rid, f"provider exception, usage unknown: {type(e).__name__}: {e}")
                ledger.failures.append({"role": role, "attempt": attempt,
                    "reason": f"provider exception held reservation {rid}: {e}"})
                raise
            entry = ledger.settle(rid, role, model=resp["model"], input_tokens=resp["input_tokens"],
                          output_tokens=resp["output_tokens"], finish_reason=resp["finish_reason"],
                          duration_s=round(time.time() - t0, 3), peak=peak, attempt=attempt)
            if resp["output_tokens"] > max_out:
                ledger.failures.append({"role": role, "attempt": attempt,
                    "reason": f"output_tokens {resp['output_tokens']} > max_output_tokens {max_out}"})
                raise StageFailure(f"{role} output exceeded max_output_tokens "
                    f"({resp['output_tokens']}>{max_out}); actual cost settled/recorded, subsequent calls stopped")
            if entry["over_reservation_cny"] > 1e-9:
                ledger.failures.append({"role": role, "attempt": attempt,
                    "reason": f"actual cost exceeded reservation by {entry['over_reservation_cny']} CNY"})
                raise StageFailure(f"{role} actual billing exceeded reservation "
                    f"(+{entry['over_reservation_cny']} CNY); recorded, subsequent calls stopped for budget review")
            if resp["finish_reason"] == "length":
                ledger.failures.append({"role": role, "attempt": attempt, "reason": "finish_reason=length truncated"})
                if attempt == 1:
                    continue  # reserve() next loop re-checks budget before re-call
                raise StageFailure(f"{role} truncated twice; incomplete result must not enter chair")
            return resp
    stage("1_data_collection", f"{len(materials)} materials")
    for e in evidence_index:
        errs = validate_schema(e, "evidence.schema.json")
        if errs: raise StageFailure(f"evidence {e.get('id')} schema invalid: {errs}")
        # fix5 F5-3: strict real dates, date-object comparison (no
        # string compare); disclosure must not postdate availability.
        try:
            disc = parse_date_strict(e["disclosure_date"], "disclosure_date")
            avail = parse_date_strict(e["available_date"], "available_date")
        except ValueError as ex:
            raise StageFailure(f"evidence {e.get('id')} date invalid: {ex}")
        if disc > avail:
            raise StageFailure(f"evidence {e['id']} disclosure_date after available_date")
        if avail > cutoff:
            raise StageFailure(f"evidence {e['id']} available after cutoff (future leakage)")
    stage("2_evidence_grading", f"{len(evidence_index)} evidence items schema-valid")
    packages = {}
    for role in ("bull", "bear"):
        try:
            packages[role] = build_package(role, [m for m in materials if m.get("owner") in ("common", role)])
        except IsolationFailure as e:
            ledger.failures.append({"role": role, "reason": str(e)}); raise StageFailure(str(e))
        stage(f"{'3' if role=='bull' else '4'}_{role}_blind_opening", f"package_sha256={packages[role]['package_sha256'][:16]}")
    bull = call("bull", packages["bull"]["content"])
    bear = call("bear", packages["bear"]["content"])
    rebuttal = call("rebuttal", bull["text"] + "\n---\n" + bear["text"])
    stage("5_rebuttal")
    # Audit: program checks + model semantic audit; model output is USED.
    audit_model = call("audit", json.dumps({"claims": claims, "evidence_index": evidence_index}, ensure_ascii=False))
    try:
        audit_result = merge_model_audit(audit_claims(claims, evidence_index),
                                         audit_model.get("structured"), claims)
    except Exception as e:
        # fix4 F2: audit module exception / missing / incomplete result ->
        # BLOCKED evidence-insufficient; Risk/Chair never called.
        return blocked(f"evidence insufficient: audit module exception or "
                       f"result missing/incomplete: {type(e).__name__}: {e}; "
                       f"no formal decision",
            extra={"evidence_insufficient": True,
                   "evidence_insufficient_reason": f"audit exception/missing: {e}",
                   "audit": {"passed": [], "quarantined": []},
                   "quarantined_claim_ids": []})
    chair_input = build_chair_input(audit_result)
    assert_no_quarantined(chair_input, audit_result)
    stage("7_evidence_audit", f"passed={len(audit_result['passed'])} quarantined={len(audit_result['quarantined'])}")
    insuff_reason = evidence_insufficient_reason(audit_result, claims)
    if insuff_reason:
        # F2: empty/no-core/all-quarantined -> BLOCKED evidence-insufficient,
        # Risk and Chair never called, no formal decision.
        return blocked(f"evidence insufficient: {insuff_reason}; no formal decision",
            extra={"evidence_insufficient": True,
                   "evidence_insufficient_reason": insuff_reason,
                   "audit": {"passed": [c["claim_id"] for c in audit_result["passed"]],
                             "quarantined": [{"claim_id": c["claim_id"], "reason": c.get("audit_reason", "")}
                                             for c in audit_result["quarantined"]]},
                   "quarantined_claim_ids": chair_input["quarantined_claim_ids"]})
    # F1: Risk/Chair formal input assembled by program from audited-passed
    # claims only. Raw Bull/Bear/Rebuttal full texts are NOT passed (nor
    # summaries/rewrites), so quarantined content cannot re-enter. Raw
    # reports used only to build claim_id->source mapping (no text copied).
    raw_reports = {"bull": bull["text"], "bear": bear["text"],
                   "rebuttal": rebuttal["text"]}
    # fix5 F5-4: archive raw texts + hash/mapping audit evidence in run
    # dir (audit trail only; never passed to Risk/Chair).
    raw_audit = raw_text_audit_evidence(audit_result, claims, raw_reports)
    if run_dir:
        os.makedirs(run_dir, exist_ok=True)
        with open(os.path.join(run_dir, "raw-text-audit.json"), "w", encoding="utf-8") as f:
            json.dump(raw_audit, f, ensure_ascii=False, indent=2)
        with open(os.path.join(run_dir, "raw-reports-archive.json"), "w", encoding="utf-8") as f:
            json.dump({k: {"sha256": raw_audit["reports"][k]["sha256"], "text": v}
                       for k, v in raw_reports.items()}, f, ensure_ascii=False, indent=2)
    stage("7b_raw_text_audit_evidence",
          ",".join(f"{k}:{v['sha256'][:12]}" for k, v in raw_audit["reports"].items()))
    try:
        decision_input = build_decision_input(audit_result, claims,
                                              raw_reports, evidence_index)
    except QuarantineViolation as e:
        return blocked(f"quarantine separation unreliable: {e}",
            extra={"evidence_insufficient": True,
                   "quarantined_claim_ids": chair_input["quarantined_claim_ids"]})
    # Risk adjudication BEFORE chair; no chair draft exists yet. Input:
    # audited decision_input (passed claims + filtered evidence + mapping)
    # + history veto state. No raw report text.
    risk_input = {"audited_decision_input": decision_input,
                  "history_veto_state": history}
    risk_input_text = json.dumps(risk_input, ensure_ascii=False)
    try:
        risk = call("risk", risk_input_text, isolation_audit=audit_result)
    except QuarantineViolation as e:
        return blocked(f"full-request isolation failed for risk (not called): {e}",
            extra={"evidence_insufficient": True})
    rd = risk.get("structured")
    if not isinstance(rd, dict):
        return blocked("risk structured decision missing; blocked, no veto record written")
    for field in ("veto_active", "veto_reasons", "evidence_ids", "signed", "signed_by"):
        if field not in rd:
            return blocked(f"risk structured field {field} missing; blocked (no defaults)")
    if rd["signed"] is not True or not rd["signed_by"]:
        return blocked("risk decision unsigned or signer identity missing; blocked")
    if not isinstance(rd["veto_active"], bool) or not isinstance(rd["veto_reasons"], list) \
            or not isinstance(rd["evidence_ids"], list):
        return blocked("risk structured field types invalid; blocked")
    try:
        rec = veto_state.append_decision(
            veto_state_path, fund_code=fund_code, veto_active=rd["veto_active"],
            veto_reasons=rd["veto_reasons"], evidence_ids=rd["evidence_ids"],
            run_id=run_id, signed=True, signed_by=rd["signed_by"], writer="risk_officer_step")
    except (veto_state.VetoStateError, PermissionError) as e:
        return blocked(f"risk decision append blocked: {e}")
    stage("8a_risk_adjudication", f"{rec['veto_id']} veto_active={rec['veto_active']}")
    veto_hash_before_chair = sha256_file(veto_state_path)
    # F1: chair likewise receives only audited decision_input + signed risk
    # decision; no raw bull/bear/rebuttal text, no summaries/rewrites.
    chair_input_text = json.dumps({"audited_decision_input": decision_input,
                                   "risk_decision": rec}, ensure_ascii=False)
    try:
        chair = call("chair", chair_input_text, isolation_audit=audit_result)
    except QuarantineViolation as e:
        return blocked(f"full-request isolation failed for chair (not called): {e}",
            extra={"evidence_insufficient": True, "veto_record": rec})
    if sha256_file(veto_state_path) != veto_hash_before_chair:
        raise StageFailure("veto state changed during chair stage; chair is read-only")
    decision = chair.get("structured") or {}
    stage("6_chair", f"decision_state={decision.get('decision_state')}")
    tmp_chair = os.path.join(run_dir, f"chair-{run_id}.json") if run_dir else f"/tmp/chair-{run_id}.json"
    os.makedirs(os.path.dirname(tmp_chair), exist_ok=True)
    with open(tmp_chair, "w", encoding="utf-8") as f: json.dump(decision, f, ensure_ascii=False)
    proc = subprocess.run([sys.executable, os.path.join(SKILL_DIR, "scripts/gate_check.py"),
                           "--chair-output", tmp_chair, "--veto-state", veto_state_path],
                          capture_output=True, text=True)
    verdict = json.loads(proc.stdout or "{}")
    stage("8b_independent_gate", f"exit={proc.returncode} pass={verdict.get('pass')}")
    if not verdict.get("pass") or proc.returncode != 0:
        # Gate failure blocks formal delivery; chair decision withheld.
        result = blocked(f"independent gate blocked delivery: {verdict.get('reasons')}", verdict)
        result.update({"gate_exit_code": proc.returncode, "veto_record": rec,
                       "audit": {"passed": [c["claim_id"] for c in audit_result["passed"]],
                                 "quarantined": [c["claim_id"] for c in audit_result["quarantined"]]}})
        if run_dir:
            with open(os.path.join(run_dir, "run-result.json"), "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        return result
    result = {"run_id": run_id, "fund_code": fund_code, "status": "COMPLETED",
              "decision": decision, "gate_verdict": verdict, "gate_exit_code": proc.returncode,
              "veto_record": rec, "audit": {"passed": [c["claim_id"] for c in audit_result["passed"]],
              "quarantined": [c["claim_id"] for c in audit_result["quarantined"]]},
              "packages": {r: {"files": p["files"], "package_sha256": p["package_sha256"]} for r, p in packages.items()},
              "ledger": ledger.summary(), "stage_log": log, "deliverable": True,
              "provider_call_boundary": call_boundary,
              "raw_text_audit": raw_audit,
              "request_capture": request_capture}
    if run_dir:
        os.makedirs(run_dir, exist_ok=True)
        with open(os.path.join(run_dir, "run-result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        stage("9_archive", run_dir)
    return result

if __name__ == "__main__":
    print("run_research: import and call with injected caller; real provider wiring is a later stage.")
