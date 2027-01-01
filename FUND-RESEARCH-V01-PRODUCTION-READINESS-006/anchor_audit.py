#!/usr/bin/env python3
"""B4-b zero-fee external hash anchoring: verify local audit chain, emit anchor record.
Usage: anchor_audit.py [audit.log.jsonl] [out.json]
Anchor record is committed to the existing public GitHub mirror; the mirror
commit then externally anchors seq+entry_hash+log_sha256. No secrets included.
"""
import hashlib, json, sys, datetime
log = sys.argv[1] if len(sys.argv) > 1 else "/home/hatch/workspace/fund-research-audit/data/audit.log.jsonl"
out = sys.argv[2] if len(sys.argv) > 2 else "anchor.json"
raw = open(log, "rb").read()
ents = [json.loads(l) for l in raw.decode().splitlines() if l.strip()]
prev = "GENESIS"
for i, e in enumerate(ents, 1):
    assert e["seq"] == i and e["prev_hash"] == prev, f"chain break seq {i}"
    body = {k: v for k, v in e.items() if k not in ("entry_hash", "signature")}
    calc = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    assert calc == e["entry_hash"], f"entry_hash mismatch seq {i}"
    prev = e["entry_hash"]
rec = {"anchor_version": 1, "anchored_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
       "entries": len(ents), "seq": ents[-1]["seq"], "entry_hash": ents[-1]["entry_hash"],
       "prev_hash": ents[-1]["prev_hash"], "log_sha256": hashlib.sha256(raw).hexdigest(),
       "chain_verified": True}
json.dump(rec, open(out, "w"), ensure_ascii=False, indent=1)
print(json.dumps(rec, ensure_ascii=False))
