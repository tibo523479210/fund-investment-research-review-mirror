"""Evidence audit (script-checkable parts) + quarantine enforcement.
Semantic checks (source truth, reasoning, omitted counter-evidence) are NOT
program-guaranteed; they need independent model audit + human acceptance."""
import re

class QuarantineViolation(Exception): pass

def audit_claims(claims, evidence_index):
    """claims: [{claim_id, text, evidence_ids, disputed?, insufficient?}]
    Pass: all cited ids exist in index. Fail -> quarantine."""
    known = {e["id"] for e in evidence_index}
    passed, quarantined = [], []
    for c in claims:
        missing = [i for i in c.get("evidence_ids", []) if i not in known]
        cited_in_text = set(re.findall(r"\b[BSC]\d+\b", c.get("text", "")))
        unknown_in_text = sorted(cited_in_text - known)
        if missing or unknown_in_text or not c.get("evidence_ids"):
            quarantined.append({**c, "audit_reason": f"missing/unknown evidence ids: {missing + unknown_in_text or 'none cited'}"})
        else:
            passed.append(c)
    return {"passed": passed, "quarantined": quarantined}

def merge_model_audit(program_result, model_structured, claims):
    """Merge program audit (number existence) with model semantic audit.
    Model output MUST be structured claim_verdicts covering every claim;
    missing/invalid/incomplete -> raise (never silently discard model audit).
    A claim passes only if BOTH audits pass; either quarantine wins."""
    if not isinstance(model_structured, dict) or not isinstance(model_structured.get("claim_verdicts"), list):
        raise QuarantineViolation("audit model structured claim_verdicts missing; audit incomplete, blocked")
    verdicts = {}
    for v in model_structured["claim_verdicts"]:
        if not isinstance(v, dict) or v.get("verdict") not in ("pass", "quarantine") or not v.get("claim_id"):
            raise QuarantineViolation(f"audit model verdict invalid: {v!r}; blocked")
        verdicts[v["claim_id"]] = v
    claim_ids = {c["claim_id"] for c in claims}
    if set(verdicts) != claim_ids:
        raise QuarantineViolation(f"audit model verdicts do not cover all claims: missing={claim_ids-set(verdicts)} extra={set(verdicts)-claim_ids}; blocked")
    passed, quarantined = [], list(program_result["quarantined"])
    q_ids = {c["claim_id"] for c in quarantined}
    for c in program_result["passed"]:
        v = verdicts[c["claim_id"]]
        if v["verdict"] == "quarantine":
            quarantined.append({**c, "audit_reason": f"model semantic audit quarantine: {v.get('reason','')}"})
            q_ids.add(c["claim_id"])
        else:
            passed.append(c)
    return {"passed": passed, "quarantined": quarantined,
            "model_verdicts": model_structured["claim_verdicts"]}

def build_chair_input(audit_result):
    """Chair receives passed claims + explicitly marked disputed/insufficient only.
    Quarantined claims can never be restored by chair."""
    items = []
    for c in audit_result["passed"]:
        mark = "disputed" if c.get("disputed") else ("insufficient" if c.get("insufficient") else "passed")
        items.append({"claim_id": c["claim_id"], "mark": mark, "text": c["text"],
                      "evidence_ids": c["evidence_ids"]})
    return {"claims": items,
            "quarantined_claim_ids": [c["claim_id"] for c in audit_result["quarantined"]]}

def assert_no_quarantined(chair_input, audit_result):
    q = {c["claim_id"] for c in audit_result["quarantined"]}
    leaked = [c["claim_id"] for c in chair_input.get("claims", []) if c["claim_id"] in q]
    if leaked:
        raise QuarantineViolation(f"quarantined claims leaked into chair input: {leaked}; chair may not restore them")
    return True


def evidence_insufficient_reason(audit_result, claims):
    """F2: empty set is NEVER audit-passed. Returns a concrete reason string
    when the run must BLOCK as evidence-insufficient, else None.
    Covers: no claims / empty audit result / no core claims (all
    core=False) / all core quarantined / no audited-valid core claim."""
    if not claims:
        return "no claims submitted; empty claim set is not audit-passed"
    if not audit_result or (not audit_result.get("passed")
                             and not audit_result.get("quarantined")):
        return "audit result empty; empty audit is not audit-passed"
    core_ids = {c["claim_id"] for c in claims if c.get("core", True)}
    if not core_ids:
        return "no core claims (all claims core=False); no valid core claim"
    passed_ids = {c["claim_id"] for c in audit_result["passed"]}
    if not (core_ids & passed_ids):
        return ("all core claims quarantined / no audited-valid core claim; "
                f"core={sorted(core_ids)} passed={sorted(passed_ids)}")
    return None

def all_core_quarantined(audit_result, claims):
    """True when evidence is insufficient for a formal decision (F2,
    including empty/no-core cases). BLOCKED; chair may not restore."""
    return evidence_insufficient_reason(audit_result, claims) is not None

# ---- F1: quarantine must not leak via raw reports / summaries / rewrites ----
def _norm(text):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(text or "").lower())

def claim_mapping(audit_result, claims, raw_reports):
    """Traceable claim_id -> source report(s) -> audit outcome mapping.
    Quarantined entries carry NO claim text (id/status/source/reason only),
    so the mapping itself cannot reintroduce quarantined content."""
    passed_ids = {c["claim_id"] for c in audit_result["passed"]}
    reasons = {c["claim_id"]: c.get("audit_reason", "")
               for c in audit_result["quarantined"]}
    mapping = []
    for c in claims:
        cid, ntext = c["claim_id"], _norm(c.get("text", ""))
        sources = [name for name, raw in (raw_reports or {}).items()
                   if cid in str(raw) or (len(ntext) >= 8 and ntext in _norm(raw))]
        mapping.append({"claim_id": cid,
                        "audit_status": "passed" if cid in passed_ids else "quarantined",
                        "source_reports": sources,
                        "audit_reason": reasons.get(cid, "")})
    return mapping

def build_decision_input(audit_result, claims, raw_reports, evidence_index):
    """Assemble Risk/Chair formal input PROGRAMMATICALLY from audited-passed
    claims only. Raw Bull/Bear/Rebuttal texts (and any summary/rewrite of
    them) are NEVER included, so quarantined content cannot re-enter via
    original text. Evidence is filtered to items cited by passed claims.
    Conservative block (QuarantineViolation) when separation cannot be
    verified: a quarantined claim's text embedded in a passed claim or in
    retained evidence, or quarantined text too short to scan reliably
    while present in retained material."""
    items = build_chair_input(audit_result)["claims"]
    cited = {i for c in audit_result["passed"] for i in c.get("evidence_ids", [])}
    evidence = [e for e in (evidence_index or []) if e.get("id") in cited]
    retained_norm = _norm(json_dumps({"claims": items, "evidence": evidence}))
    for q in audit_result["quarantined"]:
        nq = _norm(q.get("text", ""))
        if len(nq) >= 4 and nq in retained_norm:
            raise QuarantineViolation(
                f"quarantined claim {q['claim_id']} text embedded in retained "
                "passed material; cannot reliably separate, BLOCKED")
        if len(nq) < 4 and nq and nq in retained_norm:
            raise QuarantineViolation(
                f"quarantined claim {q['claim_id']} text too short to scan "
                "reliably and present in retained material; BLOCKED")
    return {"claims": items,
            "evidence_index": evidence,
            "claim_mapping": claim_mapping(audit_result, claims, raw_reports),
            "quarantined_claim_ids": [c["claim_id"]
                                      for c in audit_result["quarantined"]],
            "raw_reports_included": False}

def json_dumps(obj):
    import json as _json
    return _json.dumps(obj, ensure_ascii=False)

def assert_no_quarantined_text(serialized_input, audit_result):
    """Scan the ACTUAL complete Risk/Chair input text for quarantined claim
    content (normalized). Claim IDs in quarantine lists/mapping are
    references, not content, and are not flagged."""
    hay = _norm(serialized_input)
    leaked = [q["claim_id"] for q in audit_result["quarantined"]
              if len(_norm(q.get("text", ""))) >= 4
              and _norm(q.get("text", "")) in hay]
    if leaked:
        raise QuarantineViolation(
            f"quarantined claim content leaked into decision input: {leaked}")
    return True


# ---- fix4 F1: FULL request isolation scan (prompt + package_text) ----
_FORBIDDEN_PATTERNS = [
    (r"\{\{[^}]+\}\}", "unresolved template placeholder"),
    (r"(?:/home/|/tmp/|/Users/|[A-Za-z]:\\)[^\s\"']*", "filesystem path"),
    (r"file://", "file:// URI"),
    (r"[^\s\"']+\.(?:json|md|txt|ya?ml)(?:\b|$)", "raw report/state filename"),
    (r"(?:读取|打开|查阅|read|open)\s*(?:文件|路径|file|path)", "file-read instruction"),
]
def _distinctive_tokens(text):
    """Tokens identifying claim content: alnum words >=3 and CJK bigrams.
    Claim/evidence ids and generic words excluded."""
    t = str(text or "").lower()
    toks = {w for w in re.findall(r"[a-z0-9]{3,}", t)
            if not re.fullmatch(r"[bsc]\d+", w)}
    cjk = re.findall(r"[\u4e00-\u9fff]+", t)
    for run in cjk:
        toks |= {run[i:i+2] for i in range(len(run) - 1)}
    return toks

def assert_full_request_isolated(full_request_text, audit_result,
                                 forbidden_strings=()):
    """Scan the ACTUAL complete Risk/Chair request (rendered prompt +
    package_text), not only package_text. Blocks on: quarantined claim
    text verbatim (normalized), quarantined rewrite/summary detected by
    distinctive-token overlap, forbidden literal strings (real state/run
    paths), unresolved placeholders, filesystem paths, raw filenames,
    file-read instructions. Semantic rewrite with NO token overlap cannot
    be detected by scanning; that remains model-audit + human boundary."""
    text = str(full_request_text or "")
    assert_no_quarantined_text(text, audit_result)
    hay_tokens = _distinctive_tokens(text)
    for q in audit_result["quarantined"]:
        qt = _distinctive_tokens(q.get("text", ""))
        # No subtraction of passed-claim tokens: a rewrite embedded in a
        # passed claim must still be caught. High overlap with legit shared
        # vocabulary conservatively BLOCKs (unreliable separation).
        distinctive = qt
        if len(distinctive) >= 3:
            overlap = distinctive & hay_tokens
            if len(overlap) >= 3 and len(overlap) / len(distinctive) >= 0.5:
                raise QuarantineViolation(
                    f"quarantined claim {q['claim_id']} rewrite/summary "
                    f"detected in full request (token overlap "
                    f"{sorted(overlap)}); BLOCKED")
    for fs in forbidden_strings:
        if fs and str(fs) in text:
            raise QuarantineViolation(
                f"forbidden entrance string in full request: {fs!r}; BLOCKED")
    for pat, label in _FORBIDDEN_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            raise QuarantineViolation(
                f"unaudited-material entrance in full request ({label}: "
                f"{m.group(0)!r}); BLOCKED")
    return True


def raw_text_audit_evidence(audit_result, claims, raw_reports):
    """fix5 F5-4: auditable evidence for Bull/Bear/Rebuttal raw texts:
    per-report sha256/bytes/source + per-claim text hash, source reports,
    audit/quarantine verdict. Hashes only for quarantined text; raw texts
    themselves are archived separately by the orchestrator and are NEVER
    included in Risk/Chair input."""
    import hashlib
    def h(s): return hashlib.sha256(str(s).encode("utf-8")).hexdigest()
    reports = {name: {"source": name, "sha256": h(raw),
                      "bytes": len(str(raw).encode("utf-8")),
                      "chars": len(str(raw))}
               for name, raw in (raw_reports or {}).items()}
    mapping = claim_mapping(audit_result, claims, raw_reports)
    by_id = {c["claim_id"]: c for c in claims}
    for m in mapping:
        m["claim_text_sha256"] = h(by_id[m["claim_id"]].get("text", ""))
        m["evidence_ids"] = by_id[m["claim_id"]].get("evidence_ids", [])
    return {"reports": reports, "claim_mapping": mapping,
            "quarantined_claim_ids": [c["claim_id"] for c in audit_result["quarantined"]],
            "passed_claim_ids": [c["claim_id"] for c in audit_result["passed"]],
            "raw_text_in_decision_input": False}
