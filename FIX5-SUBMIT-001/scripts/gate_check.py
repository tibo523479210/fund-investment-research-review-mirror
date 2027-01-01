#!/usr/bin/env python3
"""Independent decision gate. Runs as separate process; exit 0 = pass, 2 = blocked.
Re-reads chair decision_state + veto state file integrity. Default-block on any
missing/corrupt/unsigned/illegal/conflicting input. Wording changes cannot bypass:
only the machine field and veto state are consulted."""
import argparse, json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DECISION_STATES, LABELS_ZH, validate_schema
from veto_state import load_state, VetoStateError

def check_gate(chair_output, veto_state_path):
    reasons = []
    if not isinstance(chair_output, dict):
        return {"pass": False, "reasons": ["chair output not an object"]}
    errs = validate_schema(chair_output, "decision.schema.json")
    if errs:
        reasons.append(f"chair output schema invalid: {errs}")
    state = chair_output.get("decision_state")
    if state not in DECISION_STATES:
        reasons.append(f"illegal decision_state {state!r}; must be one of {DECISION_STATES}")
    label = chair_output.get("decision_state_label_zh")
    if label is not None and state in LABELS_ZH and label != LABELS_ZH[state]:
        reasons.append("Chinese label inconsistent with machine field; report不合格")
    try:
        data = load_state(veto_state_path)
        cur = data["records"][-1]
    except VetoStateError as e:
        return {"pass": False, "reasons": reasons + [str(e)], "decision_state": state}
    if cur.get("signed") is not True or not cur.get("signed_by"):
        reasons.append(f"risk decision {cur.get('veto_id')} unsigned/no signer identity (default block)")
    if cur.get("veto_active") and state != "DEFER_DECISION":
        reasons.append(f"active veto {cur.get('veto_id')} conflicts with decision_state={state}; only DEFER_DECISION allowed")
    return {"pass": not reasons, "reasons": reasons, "decision_state": state,
            "veto_id": cur.get("veto_id"), "veto_active": cur.get("veto_active")}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chair-output", required=True)
    ap.add_argument("--veto-state", required=True)
    a = ap.parse_args()
    try:
        with open(a.chair_output, encoding="utf-8") as f: chair = json.load(f)
    except Exception as e:
        print(json.dumps({"pass": False, "reasons": [f"chair output unreadable: {e}"]}, ensure_ascii=False))
        return 2
    verdict = check_gate(chair, a.veto_state)
    print(json.dumps(verdict, ensure_ascii=False))
    return 0 if verdict["pass"] else 2

if __name__ == "__main__":
    sys.exit(main())
