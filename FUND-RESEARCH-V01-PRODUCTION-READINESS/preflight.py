#!/usr/bin/env python3
"""Production-readiness preflight: fail-closed blocker check. No API, no cost.
Reads a JSON evidence file; every blocker must be explicitly satisfied with
evidence_ref, otherwise verdict = NOT_READY. Never defaults to pass."""
import json, sys
BLOCKERS = [
 "real_4d_repeatability", "provider_per_request_hard_cap",
 "independent_audit_host_mtls_worm", "max_tokens_server_enforcement",
 "unfreeze_compliance_adjudication", "data_layer_4b_gaps",
]
def check(ev):
    rows = []
    for b in BLOCKERS:
        e = ev.get(b) or {}
        ok = e.get("status") == "satisfied" and bool(e.get("evidence_ref"))
        rows.append({"blocker": b, "satisfied": ok,
                     "status": e.get("status", "missing"),
                     "evidence_ref": e.get("evidence_ref")})
    ready = all(r["satisfied"] for r in rows)
    return {"verdict": "PRODUCTION_READY" if ready else "NOT_READY",
            "blockers": rows,
            "unsatisfied": [r["blocker"] for r in rows if not r["satisfied"]]}
if __name__ == "__main__":
    ev = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else {}
    r = check(ev); print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r["verdict"] == "PRODUCTION_READY" else 2)
