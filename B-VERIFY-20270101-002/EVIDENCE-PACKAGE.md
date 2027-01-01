# B-VERIFY-20270101-002 Evidence Package (read-only supplement)

Generated as evidence supplement only. No new task executed, no authorization reissued, no code/config/audit/report/history modified. Signature values and secrets are not included.

## 1. Complete original files (mirror B-VERIFY-20270101-002/)

### task.json
- Path: `B-VERIFY-20270101-002/task.json` (public mirror, main)
- SHA256: `ef41463c6528909aff67ac310475ebe3ac3451d4113fe1e44e3bd0a17b0b1663`

```json
{"acceptance_criteria": "execution report with real queried values + sha256 manifest in outbox; authorization_consumed audit event recorded before execution; status transitions recorded; result pushed for ChatGPT independent review", "authorization": {"source": "chatgpt"}, "created_at": "2027-01-01T20:11:52+08:00", "expires_at": "2027-01-04T20:11:52+08:00", "input_commit": "b6f11e4", "instructions": "B-tier second real handoff verification: read only whitelisted handover status files and really query and return system version, poller version, state machine state, authorization mechanism status, latest task status, handover queue count. No fund research, no project file modification, no arbitrary shell.", "output_commit": null, "parent_task_id": "B-VERIFY-20270101-001", "query": "handover_status", "sha256_manifest": null, "status": "PENDING", "target_files": [], "task_id": "B-VERIFY-20270101-002", "task_type": "harmless_report"}
```

### authorization-summary.json
- Path: `B-VERIFY-20270101-002/authorization-summary.json` (public mirror, main)
- SHA256: `b7f7f66f2976ba240380a0147713f8b3e624f7bcebe33df18cb1eb3cb09603cf`

```json
{
 "auth_id": "AUTH-B523BC2B8F004321",
 "task_id": "B-VERIFY-20270101-002",
 "task_sha256": "ef41463c6528909aff67ac310475ebe3ac3451d4113fe1e44e3bd0a17b0b1663",
 "authorized_at": "2027-01-01T12:12:32+00:00",
 "authorized_by": "user",
 "scope": "harmless_report",
 "expires_at": "2027-01-04T12:12:32+00:00",
 "signature_present": true
}
```

### status.json
- Path: `B-VERIFY-20270101-002/status.json` (public mirror, main)
- SHA256: `db0093425829fcc198f158b8d704aa34aaa6ff0e49d0af3cac8a376ad8e8d8d1`

```json
{
 "task_id": "B-VERIFY-20270101-002",
 "final_state": {
  "status": "REVIEW_PENDING",
  "claimed": true,
  "transitions": [
   {
    "from": "PENDING",
    "to": "RUNNING",
    "at": "2027-01-01T20:12:36+08:00",
    "reason": "claimed by poller"
   },
   {
    "from": "RUNNING",
    "to": "TESTING",
    "at": "2027-01-01T20:12:36+08:00",
    "reason": "harmless executor done"
   },
   {
    "from": "TESTING",
    "to": "SUBMITTED",
    "at": "2027-01-01T20:12:36+08:00",
    "reason": "report+manifest written to outbox"
   },
   {
    "from": "SUBMITTED",
    "to": "REVIEW_PENDING",
    "at": "2027-01-01T20:12:36+08:00",
    "reason": "awaiting ChatGPT review"
   }
  ],
  "task_type": "harmless_report",
  "content_sha256": "ef41463c6528909aff67ac310475ebe3ac3451d4113fe1e44e3bd0a17b0b1663",
  "auth_id": "AUTH-B523BC2B8F004321",
  "authorized_by": "user",
  "updated_at": "2027-01-01T20:12:36+08:00",
  "output_files": [
   "collaboration/outbox/muse-to-chatgpt/execution-reports/B-VERIFY-20270101-002-EXECUTION-REPORT.md",
   "collaboration/outbox/muse-to-chatgpt/test-results/B-VERIFY-20270101-002-MANIFEST.sha256"
  ]
 }
}
```

### audit-excerpt.log
- Path: `B-VERIFY-20270101-002/audit-excerpt.log` (public mirror, main)
- SHA256: `de5d3a811c6a02d00ba55649fb641cc878edf69c0438d19d81441abcd1721b45`

```text
{"at": "2027-01-01T20:12:29+08:00", "event": "authorization_rejected", "task_id": "B-VERIFY-20270101-002", "detail": "no signed authorization record for task (source field does not authorize)"}
{"at": "2027-01-01T20:12:36+08:00", "event": "authorization_verified", "task_id": "B-VERIFY-20270101-002", "detail": "AUTH-B523BC2B8F004321"}
{"at": "2027-01-01T20:12:36+08:00", "event": "authorization_consumed", "event_id": "EVT-0FDD5FABF7DF4558", "task_id": "B-VERIFY-20270101-002", "auth_id": "AUTH-B523BC2B8F004321", "content_sha256": "ef41463c6528909aff67ac310475ebe3ac3451d4113fe1e44e3bd0a17b0b1663", "consumed_at": "2027-01-01T20:12:36+08:00", "executor_id": "muse-poller@htch-runtime", "authorization_verification_result": "verified", "execution_scope": "harmless_report"}
{"at": "2027-01-01T20:12:44+08:00", "event": "rejected_already_processed", "task_id": "B-VERIFY-20270101-002", "detail": "REVIEW_PENDING"}
```

### EXECUTION-REPORT.md
- Path: `B-VERIFY-20270101-002/EXECUTION-REPORT.md` (public mirror, main)
- SHA256: `e7cd75fd5cb5774118ae706d5d6074627bb3873e0f65d16ddb72a00e9c912707`

```markdown
# Execution Report B-VERIFY-20270101-002

- executed_at: 2027-01-01T20:12:36+08:00
- task_type: harmless_report
- instructions: B-tier second real handoff verification: read only whitelisted handover status files and really query and return system version, poller version, state machine state, authorization mechanism status, latest task status, handover queue count. No fund research, no project file modification, no arbitrary shell.
- result: harmless report written; no project files modified

## Handover status (real query of whitelisted files)

- system_version: 0.1.0-stage3-fix5 (source: collaboration/status.json)
- poller_version: 1.1.0 (source: collaboration/scripts/poll_instructions.py)
- executor_id: muse-poller@htch-runtime
- state_machine: version=1.0 states=PENDING,RUNNING,TESTING,SUBMITTED,REVIEW_PENDING,REVIEW_FAILED,REVISION_REQUIRED,REVIEW_PASSED,DEPLOYMENT_CANDIDATE,WAITING_USER_APPROVAL,DEPLOYED,FAILED (source: collaboration/state/workflow-state.json)
- authorization_mechanism: signed-record HMAC, authorizations=2 consumed=1 revocations=0 (source: collaboration/state/authorizations/)
- latest_task: B-VERIFY-20270101-002 status=RUNNING updated_at=2027-01-01T20:12:36+08:00 (source: collaboration/state/task-index.json)
- handover_queue_count: 3 pending instruction(s) not yet in task-index: TEST-TASK-BADHASH,TEST-TASK-BADSTATUS,TEST-TASK-UNAUTHORIZED
- review_status: REVIEW_PENDING latest_submission=FIX5-SUBMIT-001 (source: collaboration/status.json)
```

### MANIFEST.sha256
- Path: `B-VERIFY-20270101-002/MANIFEST.sha256` (public mirror, main)
- SHA256: `f4f1e5f8c4287ac502965e8b9bb5926b2d99f46b1dcc94ae00cbdbfd0a0afeff`

```text
e7cd75fd5cb5774118ae706d5d6074627bb3873e0f65d16ddb72a00e9c912707  collaboration/outbox/muse-to-chatgpt/execution-reports/B-VERIFY-20270101-002-EXECUTION-REPORT.md
```

### EVIDENCE-SUPPLEMENT.md
- Path: `B-VERIFY-20270101-002/EVIDENCE-SUPPLEMENT.md`
- Status: unavailable (does not exist for round 2; round 1 supplement is at `B-VERIFY-20270101-001/EVIDENCE-SUPPLEMENT.md`)

## 2. Key code evidence (actual code, path + line numbers)

Poller file SHA256: `e68ba3a065e31c62f5347bd71c54b0803303ad6406ea3b89a588ea990de3d796`

### 2.1 authorization_consumed audit event write logic
audit_record fsyncs each event; consume_authorization builds the full event record and writes it to audit-log.

`collaboration/scripts/poll_instructions.py` lines 101-139:
```python
101: def audit(event, task_id, detail):
102:     audit_record({"at": now(), "event": event, "task_id": task_id, "detail": detail})
103: 
104: def audit_record(rec):
105:     os.makedirs(os.path.dirname(AUDIT_LOG), exist_ok=True)
106:     with open(AUDIT_LOG, "a") as f:
107:         f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())
108: 
109: def consume_authorization(task, path, auth_rec):
110:     """Atomically consume a verified authorization BEFORE execution.
111:     Persistent O_EXCL record under consumed/ (survives restart, concurrent
112:     pollers cannot both win) + explicit authorization_consumed audit event.
113:     Returns (event_record, error). Any failure denies execution.
114:     Audit/record contain no secret or signature value."""
115:     tid = task["task_id"]; auth_id = str(auth_rec["auth_id"])
116:     if not re.match(r"^AUTH-[A-Z0-9]{8,64}$", auth_id):
117:         return None, "invalid auth_id for consumption"
118:     os.makedirs(CONSUMED_DIR, exist_ok=True)
119:     rec = {"event": "authorization_consumed", "event_id": "EVT-" + uuid.uuid4().hex[:16].upper(),
120:            "task_id": tid, "auth_id": auth_id, "content_sha256": sha256_file(path),
121:            "consumed_at": now(), "executor_id": EXECUTOR_ID,
122:            "authorization_verification_result": "verified",
123:            "execution_scope": task["task_type"]}
124:     dest = os.path.join(CONSUMED_DIR, auth_id + ".json")
125:     try:
126:         fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
127:     except FileExistsError:
128:         return None, "authorization already consumed (replay denied)"
129:     except OSError as e:
130:         return None, f"authorization consumption failed: {e}"
131:     try:
132:         with os.fdopen(fd, "w") as f:
133:             json.dump(rec, f, ensure_ascii=False, indent=2); f.write("\n")
134:             f.flush(); os.fsync(f.fileno())
135:         audit_record({"at": rec["consumed_at"], **rec})
136:     except Exception as e:
137:         # Consumption record persists (fail closed); execution denied.
138:         return None, f"authorization consumption audit failed: {e}"
139:     return rec, None
```

### 2.2 Atomic consumption after verification, before execution
verify_authorization -> audit authorization_verified -> consume_authorization -> only then claim/RUNNING/execute. Consumption failure denies execution.

`collaboration/scripts/poll_instructions.py` lines 279-296:
```python
279:                 auth_rec, auth_err = verify_authorization(task, path, idx)
280:                 if auth_err:
281:                     audit("authorization_rejected", tid, auth_err)
282:                     results.append({"task_id":tid,"result":"rejected_unauthorized","reason":auth_err}); continue
283:                 audit("authorization_verified", tid, auth_rec["auth_id"])
284:                 consumed, consume_err = consume_authorization(task, path, auth_rec)
285:                 if consume_err:
286:                     audit("authorization_consume_rejected", tid, consume_err)
287:                     results.append({"task_id":tid,"result":"rejected_unauthorized","reason":consume_err}); continue
288:                 # atomic claim
289:                 idx["tasks"][tid]={"status":"PENDING","claimed":True,"transitions":[],"task_type":task["task_type"],
290:                                    "content_sha256":sha256_file(path),"auth_id":auth_rec["auth_id"],
291:                                    "authorized_by":auth_rec["authorized_by"]}
292:                 transition(idx,tid,"RUNNING","claimed by poller"); save_index(idx)
293:                 try:
294:                     if task["task_type"] not in WHITELIST_TYPES:
295:                         transition(idx,tid,"TESTING","non-whitelist: awaiting user approval path")
296:                         transition(idx,tid,"SUBMITTED","report only")
```

### 2.3 Concurrent duplicate-consumption prevention
O_CREAT|O_EXCL persistent consumed record: exactly one concurrent winner; pollers also serialized by flock.

`collaboration/scripts/poll_instructions.py` lines 119-139:
```python
119:     rec = {"event": "authorization_consumed", "event_id": "EVT-" + uuid.uuid4().hex[:16].upper(),
120:            "task_id": tid, "auth_id": auth_id, "content_sha256": sha256_file(path),
121:            "consumed_at": now(), "executor_id": EXECUTOR_ID,
122:            "authorization_verification_result": "verified",
123:            "execution_scope": task["task_type"]}
124:     dest = os.path.join(CONSUMED_DIR, auth_id + ".json")
125:     try:
126:         fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
127:     except FileExistsError:
128:         return None, "authorization already consumed (replay denied)"
129:     except OSError as e:
130:         return None, f"authorization consumption failed: {e}"
131:     try:
132:         with os.fdopen(fd, "w") as f:
133:             json.dump(rec, f, ensure_ascii=False, indent=2); f.write("\n")
134:             f.flush(); os.fsync(f.fileno())
135:         audit_record({"at": rec["consumed_at"], **rec})
136:     except Exception as e:
137:         # Consumption record persists (fail closed); execution denied.
138:         return None, f"authorization consumption audit failed: {e}"
139:     return rec, None
```

`collaboration/scripts/poll_instructions.py` lines 255-258:
```python
255:     try:
256:         idx=load_index()
257:         seen=set()
258:         for d in INSTR_DIRS:
```

### 2.4 Restart recovery of consumed state
Consumed state is a persistent file under state/authorizations/consumed/, re-read on every verification; tampered/symlink/unreadable records deny.

`collaboration/scripts/poll_instructions.py` lines 141-155:
```python
141: def consumed_state(auth_rec, tid, digest):
142:     """None if unconsumed; error string if consumed/tampered."""
143:     dest = os.path.join(CONSUMED_DIR, str(auth_rec["auth_id"]) + ".json")
144:     if not os.path.exists(dest):
145:         return None
146:     if os.path.islink(dest):
147:         return "authorization consumption record is a symlink (tamper denied)"
148:     try:
149:         rec = json.load(open(dest))
150:     except Exception:
151:         return "authorization consumption record unreadable (tamper denied)"
152:     if rec.get("task_id") != tid or rec.get("auth_id") != auth_rec["auth_id"] \
153:             or str(rec.get("content_sha256", "")).lower() != digest.lower():
154:         return "authorization consumption record tampered/mismatched (denied)"
155:     return "authorization already consumed (replay denied)"
```

`collaboration/scripts/poll_instructions.py` lines 184-193:
```python
184:         if err:
185:             errors.append(err); continue
186:         if os.path.exists(os.path.join(REVOKE_DIR, str(rec["auth_id"]) + ".json")):
187:             errors.append("authorization revoked"); continue
188:         if rec["auth_id"] in used:
189:             errors.append("authorization already consumed (replay denied)"); continue
190:         cerr = consumed_state(rec, tid, digest)
191:         if cerr:
192:             errors.append(cerr); continue
193:         return rec, None
```

### 2.5 Whitelist file reading and path restrictions
Instruction symlink/traversal/target_files guards in validate(); status query reads only the three STATUS_WHITELIST files.

`collaboration/scripts/poll_instructions.py` lines 57-99:
```python
57:     """Return (task, error). Integrity (SHA256 sidecar) and authorization
58:     (source whitelist) are checked separately: a matching hash only proves
59:     the file is unaltered, never that the task was authorized."""
60:     # Symlink / traversal guard: instruction must be a real file directly
61:     # inside one of the instruction directories.
62:     if os.path.islink(path): return None, "instruction file is a symlink"
63:     real=os.path.realpath(path)
64:     if os.path.dirname(real) not in [os.path.realpath(d) for d in INSTR_DIRS]:
65:         return None, "instruction file outside instruction directories"
66:     try:
67:         with open(path) as f: task=json.load(f)
68:     except Exception as e: return None, f"invalid JSON: {e}"
69:     for k in REQUIRED:
70:         if k not in task: return None, f"missing field {k}"
71:     tid=task["task_id"]
72:     if not isinstance(tid,str) or not TASK_ID_RE.match(tid): return None, f"invalid task_id: {tid!r}"
73:     if os.path.basename(path)!=tid+".json": return None, "filename does not match task_id"
74:     if task["status"]!="PENDING": return None, f"status not PENDING: {task['status']}"
75:     auth=task.get("authorization")
76:     src=auth.get("source") if isinstance(auth,dict) else auth
77:     if src not in ALLOWED_SOURCES: return None, f"unauthorized source: {src!r}"
78:     for tf in task.get("target_files") or []:
79:         if not isinstance(tf,str) or tf.startswith("/") or "\\" in tf or ".." in tf.split("/"):
80:             return None, f"unsafe target_file: {tf!r}"
81:     # Expiry / anti-replay window
82:     try:
83:         created=datetime.datetime.fromisoformat(str(task["created_at"]).replace("Z","+00:00"))
84:         if created.tzinfo is None: created=created.replace(tzinfo=datetime.timezone.utc)
85:         exp_raw=task.get("expires_at")
86:         if exp_raw:
87:             expires=datetime.datetime.fromisoformat(str(exp_raw).replace("Z","+00:00"))
88:             if expires.tzinfo is None: expires=expires.replace(tzinfo=datetime.timezone.utc)
89:         else:
90:             expires=created+datetime.timedelta(days=DEFAULT_TTL_DAYS)
91:     except Exception as e: return None, f"invalid created_at/expires_at: {e}"
92:     if datetime.datetime.now(datetime.timezone.utc)>expires: return None, "task expired"
93:     sidecar=path+".sha256"
94:     if os.path.islink(sidecar): return None, "sha256 sidecar is a symlink"
95:     if not os.path.exists(sidecar): return None, "missing sha256 sidecar (integrity unproven)"
96:     expect=open(sidecar).read().split()[0].strip().lower()
97:     if sha256_file(path)!=expect: return None, "sha256 mismatch"
98:     return task, None
99: 
```

`collaboration/scripts/poll_instructions.py` lines 196-204:
```python
196: STATUS_WHITELIST = ["collaboration/status.json", "collaboration/state/workflow-state.json",
197:                     "collaboration/state/task-index.json"]
198: 
199: def query_handover_status():
200:     """Real read of whitelisted status files only. Returns markdown lines
201:     with actual values and their source files (no template placeholders)."""
202:     def load(rel):
203:         with open(os.path.join(ROOT, rel)) as f: return json.load(f)
204:     status = load(STATUS_WHITELIST[0]); wf = load(STATUS_WHITELIST[1]); idx = load(STATUS_WHITELIST[2])
```

### 2.6 Real read results written into execution report
query_handover_status reads whitelisted files and returns actual values with sources; execute_harmless writes them into the report and writes the manifest hash.

`collaboration/scripts/poll_instructions.py` lines 199-248:
```python
199: def query_handover_status():
200:     """Real read of whitelisted status files only. Returns markdown lines
201:     with actual values and their source files (no template placeholders)."""
202:     def load(rel):
203:         with open(os.path.join(ROOT, rel)) as f: return json.load(f)
204:     status = load(STATUS_WHITELIST[0]); wf = load(STATUS_WHITELIST[1]); idx = load(STATUS_WHITELIST[2])
205:     tasks = idx.get("tasks", {})
206:     latest_id, latest = None, {}
207:     for tid, rec in tasks.items():
208:         if latest_id is None or str(rec.get("updated_at", "")) > str(latest.get("updated_at", "")):
209:             latest_id, latest = tid, rec
210:     instr_files = []
211:     for d in INSTR_DIRS:
212:         if os.path.isdir(d):
213:             instr_files += [n[:-5] for n in os.listdir(d) if n.endswith(".json")]
214:     queue = sorted(set(instr_files) - set(tasks))
215:     def count_json(d):
216:         return len([n for n in os.listdir(d) if n.endswith(".json")]) if os.path.isdir(d) else 0
217:     lines = [
218:         f"- system_version: {status.get('project_version')} (source: {STATUS_WHITELIST[0]})",
219:         f"- poller_version: {POLLER_VERSION} (source: collaboration/scripts/poll_instructions.py)",
220:         f"- executor_id: {EXECUTOR_ID}",
221:         f"- state_machine: version={wf.get('version')} states={','.join(wf.get('states', []))} (source: {STATUS_WHITELIST[1]})",
222:         f"- authorization_mechanism: signed-record HMAC, authorizations={count_json(AUTH_DIR)} "
223:         f"consumed={count_json(CONSUMED_DIR)} revocations={count_json(REVOKE_DIR)} (source: collaboration/state/authorizations/)",
224:         f"- latest_task: {latest_id} status={latest.get('status')} updated_at={latest.get('updated_at')} (source: {STATUS_WHITELIST[2]})",
225:         f"- handover_queue_count: {len(queue)} pending instruction(s) not yet in task-index: {','.join(queue) or 'none'}",
226:         f"- review_status: {status.get('review_status')} latest_submission={status.get('latest_submission')} (source: {STATUS_WHITELIST[0]})",
227:     ]
228:     return lines
229: 
230: def execute_harmless(task):
231:     """Whitelist action: write execution report + manifest to outbox. Never touches project files."""
232:     tid=task["task_id"]
233:     rep_dir=os.path.join(COLLAB,"outbox/muse-to-chatgpt/execution-reports"); os.makedirs(rep_dir,exist_ok=True)
234:     rep=os.path.join(rep_dir,f"{tid}-EXECUTION-REPORT.md")
235:     extra = ""
236:     if task.get("query") == "handover_status":
237:         extra = "\n## Handover status (real query of whitelisted files)\n\n" + \
238:                 "\n".join(query_handover_status()) + "\n"
239:     with open(rep,"w") as f:
240:         f.write(f"# Execution Report {tid}\n\n- executed_at: {now()}\n- task_type: {task['task_type']}\n"
241:                 f"- instructions: {task['instructions']}\n- result: harmless report written; no project files modified\n{extra}")
242:     man=os.path.join(COLLAB,"outbox/muse-to-chatgpt/test-results",f"{tid}-MANIFEST.sha256")
243:     os.makedirs(os.path.dirname(man),exist_ok=True)
244:     with open(man,"w") as f: f.write(f"{sha256_file(rep)}  {os.path.relpath(rep,ROOT)}\n")
245:     return rep, man
246: 
247: def git(*args, check=False):
248:     return subprocess.run(["git","-C",ROOT]+list(args),capture_output=True,text=True,check=check)
```

## 3. Real execution evidence (per item)

Execution/read time for all queried values: 2027-01-01T20:12:36+08:00 (report `executed_at`, consumed_at, status transitions all same second). Values below are the original results recorded in EXECUTION-REPORT.md at execution time; this supplement did not re-run the task.

| Item | Read time | Source file path | Original result | Report field |
|---|---|---|---|---|
| System version | 2027-01-01T20:12:36+08:00 | collaboration/status.json (`project_version`) | 0.1.0-stage3-fix5 | system_version |
| Poller version | 2027-01-01T20:12:36+08:00 | collaboration/scripts/poll_instructions.py (`POLLER_VERSION`, line 16) | 1.1.0 | poller_version |
| State machine | 2027-01-01T20:12:36+08:00 | collaboration/state/workflow-state.json (`version`,`states`) | version=1.0, 12 states: PENDING,RUNNING,TESTING,SUBMITTED,REVIEW_PENDING,REVIEW_FAILED,REVISION_REQUIRED,REVIEW_PASSED,DEPLOYMENT_CANDIDATE,WAITING_USER_APPROVAL,DEPLOYED,FAILED | state_machine |
| Authorization records | 2027-01-01T20:12:36+08:00 | collaboration/state/authorizations/ (count of *.json) | authorizations=2 | authorization_mechanism |
| Consumed count | 2027-01-01T20:12:36+08:00 | collaboration/state/authorizations/consumed/ | consumed=1 (this task's own consumption, recorded before execution) | authorization_mechanism |
| Revocations | 2027-01-01T20:12:36+08:00 | collaboration/state/authorizations/revocations/ | revocations=0 | authorization_mechanism |
| Latest task status | 2027-01-01T20:12:36+08:00 | collaboration/state/task-index.json | B-VERIFY-20270101-002 status=RUNNING updated_at=2027-01-01T20:12:36+08:00 (snapshot during execution; final state REVIEW_PENDING per status.json) | latest_task |
| Handover queue count | 2027-01-01T20:12:36+08:00 | instruction dirs minus task-index | 3 not yet in task-index: TEST-TASK-BADHASH,TEST-TASK-BADSTATUS,TEST-TASK-UNAUTHORIZED (invalid historical test tasks, rejected on each poll; not valid pending work) | handover_queue_count |
| Round 1 report exists | checked in this supplement (read-only) | collaboration/outbox/muse-to-chatgpt/execution-reports/B-VERIFY-20270101-001-EXECUTION-REPORT.md and mirror B-VERIFY-20270101-001/EXECUTION-REPORT.md | exists, SHA256 38f0ad728e04e5cf649f5b256bc49a25c243ebcffe934f16fc551aa1485b98f6 | n/a (supplement check) |

## 4. Hash and evidence-chain verification

- Original task content SHA256 (task.json, mirror + private instruction file identical): `ef41463c6528909aff67ac310475ebe3ac3451d4113fe1e44e3bd0a17b0b1663`
- Authorization-bound content SHA256 (authorization-summary.json task_sha256; status.json content_sha256; consumed event content_sha256): `ef41463c6528909aff67ac310475ebe3ac3451d4113fe1e44e3bd0a17b0b1663`
- Final report SHA256 (EXECUTION-REPORT.md): `e7cd75fd5cb5774118ae706d5d6074627bb3873e0f65d16ddb72a00e9c912707`
- MANIFEST.sha256 file SHA256: `f4f1e5f8c4287ac502965e8b9bb5926b2d99f46b1dcc94ae00cbdbfd0a0afeff`

Per-delivery-file actual SHA256: see section 1 (each file listed with its hash).

Consistency conclusion:
- Task hash = authorization-bound hash = status content hash = consumed-event hash: consistent.
- MANIFEST.sha256 contains exactly the report hash e7cd75fd...2707 pointing at the private outbox report path; mirror EXECUTION-REPORT.md hashes to the same value: consistent (same file content).
- Audit excerpt chain: authorization_rejected 20:12:29 (no signed record) -> authorization_verified 20:12:36 -> authorization_consumed EVT-0FDD5FABF7DF4558 20:12:36 -> rejected_already_processed 20:12:44: consistent with status transitions.
- Known apparent inconsistencies, explained, not corrected: task.json remains PENDING with null output_commit/sha256_manifest because it is the immutable signed instruction; final state lives in task-index/status.json. Report latest_task shows RUNNING because it is an execution-time snapshot; final state is REVIEW_PENDING. Queue count 3 counts invalid historical test tasks not in task-index.
- No other inconsistency found. Historical records were not modified.

## 5. Test evidence (real run vs Mock)

| # | Item | Type | Method | Actual result | Evidence location |
|---|---|---|---|---|---|
| 1 | Authorization verification success | Real run | Live poll after user confirmation | authorization_verified 20:12:36 AUTH-B523BC2B8F004321 | audit-excerpt.log |
| 2 | Atomic consumption success | Real run | Same live poll, before execution | authorization_consumed EVT-0FDD5FABF7DF4558 20:12:36 | audit-excerpt.log; consumed record |
| 3 | Duplicate consumption/execution rejected | Real run | Poller re-run 20:12:44 | rejected_already_processed REVIEW_PENDING, not re-executed | audit-excerpt.log |
| 4 | Concurrent consumption anti-replay | Local test (temp dirs, real processes) | test_consumption.py 6-process race | 10/10 passed incl. single winner | collaboration/scripts/test_consumption.py |
| 5 | Restart recovery | Local test | test_consumption.py + test_poll_remediation.py fresh process re-read | passed (consumed state persists, replay denied) | collaboration/scripts/test_consumption.py, test_poll_remediation.py |
| 6 | Whitelist real file reading | Real run | handover_status query in live execution | Real values in report with sources | EXECUTION-REPORT.md |
| 7 | Missing file handling | Local test | test_poll_remediation.py / test_authz.py missing sidecar/record cases | 13/13 + 13/13 passed | collaboration/scripts/test_poll_remediation.py, test_authz.py |
| 8 | Unauthorized path rejection | Local test + real run | Traversal/symlink tests; live source-only rejection 20:12:29 | passed; live authorization_rejected recorded | test files above; audit-excerpt.log |
| 9 | Report hash verification | Real check | sha256sum of report vs MANIFEST | e7cd75fd...2707 matches | MANIFEST.sha256, section 4 |
| 10 | Historical regression | Local test | authz 13/13, poll remediation 13/13, REST 9/9, MCP 9/9, protocol remediation 20/20 (run during round-2 preparation, before execution) | all passed | collaboration/scripts/test_*.py, collaboration/relay/test*.mjs |

Mock note: relay REST/MCP tests use mocked GitHub API (node), not live ChatGPT client verification. Bearer compatibility with a real ChatGPT client remains unverified. This supplement did not re-run tests or tasks.
