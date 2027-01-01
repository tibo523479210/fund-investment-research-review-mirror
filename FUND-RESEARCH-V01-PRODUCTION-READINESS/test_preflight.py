#!/usr/bin/env python3
import sys; sys.path.insert(0, __file__.rsplit("/",1)[0])
from preflight import check, BLOCKERS
assert check({})["verdict"] == "NOT_READY"
assert len(check({})["unsatisfied"]) == len(BLOCKERS)
# satisfied without evidence_ref must NOT pass (no paper pass)
ev = {b: {"status": "satisfied"} for b in BLOCKERS}
assert check(ev)["verdict"] == "NOT_READY"
ev = {b: {"status": "satisfied", "evidence_ref": "x"} for b in BLOCKERS}
assert check(ev)["verdict"] == "PRODUCTION_READY"
ev["real_4d_repeatability"] = {"status": "waived", "evidence_ref": "x"}
assert check(ev)["verdict"] == "NOT_READY"  # waiver != satisfied
print("preflight 5/5 passed")
