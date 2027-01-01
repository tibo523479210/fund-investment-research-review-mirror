"""Append-only veto state: hash chain + trusted tail anchor + file lock.

SECURITY BOUNDARY:
- `writer` is only a program role marker, NOT identity authentication. Any
  code that can import this module can pass writer="risk_officer_step".
  Without OS-level identity isolation this is a SOFTWARE LOGIC constraint,
  not strong permission isolation.
- Plain SHA256 hash chain is NOT an unforgeable signature. Anyone able to
  rewrite the whole state file can recompute the entire chain. The separate
  anchor file (tail hash + record count) detects a rewritten chain only if
  the anchor itself is not also rewritten. Real protection needs an
  external anchor / key the writer cannot access.
- Release/init authorizations must be pre-registered in a separate registry
  via register_authorization() (distinct explicit human step). Fabricated
  records not in the registry are rejected. Whoever can write the registry
  can authorize: software-logic boundary, documented not hidden.
- SOFTWARE-LOGIC AUTHORIZATION IS NOT REAL IDENTITY AUTHENTICATION. The
  registry checks authorizer_id != reviewer_id as strings and verifies
  scope/fund/target/expiry/single-use/content hash; it does NOT prove two
  real humans approved (no signatures, no IdP, no OS identity). Do not
  claim dual-person authentication. veto_release authorizations MUST carry
  a valid, unexpired expires_at; missing/unparseable/expired = block.
"""
import contextlib, datetime, errno, fcntl, json, os, time, uuid
from common import canonical, sha256_text, validate_schema, parse_ts_strict, normalize_fund_code

class VetoStateError(Exception): pass
ACTIONS = ("init", "decision", "release")

def _record_hash(rec):
    return sha256_text(canonical({k: v for k, v in rec.items() if k != "record_hash"}))
def _anchor_path(p): return p + ".anchor.json"
def _registry_path(p): return p + ".authorizations.json"

@contextlib.contextmanager
def _locked(path, exclusive=True, timeout_s=30.0):
    """Cross-process flock with bounded wait. Writer=LOCK_EX, reader=LOCK_SH,
    so a reader can never observe the intermediate state between the state
    file replace and the anchor replace. flock is released by the OS if a
    holder dies (no permanent lock); bounded wait prevents indefinite hang
    if a live holder wedges. NOT re-entrant: code holding the lock must use
    the *_unlocked internals (fix4 G: post-write verification inside lock)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".lock", "a+") as lf:
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fcntl.flock(lf, mode | fcntl.LOCK_NB); break
            except OSError as e:
                if e.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                if time.monotonic() >= deadline:
                    raise VetoStateError(
                        f"veto state lock timeout after {timeout_s}s (default block)")
                time.sleep(0.005)
        try: yield
        finally: fcntl.flock(lf, fcntl.LOCK_UN)

def _atomic_write(path, data):
    tmp = f"{path}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)

def _write_anchor(path, data):
    a = {"fund_code": data["fund_code"], "record_count": len(data["records"]),
         "tail_hash": data["records"][-1]["record_hash"],
         "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    a["anchor_hash"] = sha256_text(canonical({k: a[k] for k in ("fund_code", "record_count", "tail_hash")}))
    _atomic_write(_anchor_path(path), a); return a

def _verify_anchor(path, data):
    ap = _anchor_path(path)
    if not os.path.isfile(ap):
        raise VetoStateError("veto anchor file missing (default block)")
    try:
        with open(ap, encoding="utf-8") as f: a = json.load(f)
    except Exception as e:
        raise VetoStateError(f"veto anchor unreadable/corrupt: {e} (default block)")
    if a.get("anchor_hash") != sha256_text(canonical({k: a.get(k) for k in ("fund_code", "record_count", "tail_hash")})):
        raise VetoStateError("veto anchor internally inconsistent (default block)")
    if (a.get("fund_code") != data["fund_code"] or a.get("record_count") != len(data["records"])
            or a.get("tail_hash") != data["records"][-1]["record_hash"]):
        raise VetoStateError("veto state does not match trusted tail anchor; possible whole-chain rewrite (default block)")

def authorization_content_hash(auth):
    return sha256_text(canonical({k: v for k, v in auth.items() if k != "content_hash"}))

def _parse_ts(v, name):
    # fix5 F5-3: explicit timezone required; naive/ambiguous rejected.
    try: return parse_ts_strict(v, name)
    except ValueError as e: raise VetoStateError(f"{e} (default block)")

def register_authorization(path, auth):
    """Explicit separate human step; only way an authorization is verifiable."""
    for k in ("authorization_id", "authorizer_id", "reviewer_id", "scope", "fund_code", "issued_at"):
        if not isinstance(auth.get(k), str) or not auth[k]:
            raise VetoStateError(f"authorization missing/invalid field {k}")
    if auth["authorizer_id"] == auth["reviewer_id"]:
        raise VetoStateError("authorizer and reviewer must differ")
    if auth["scope"] not in ("veto_release", "veto_state_init"):
        raise VetoStateError(f"unknown authorization scope {auth['scope']!r}")
    issued = _parse_ts(auth["issued_at"], "issued_at")
    if auth["scope"] == "veto_release":
        if not isinstance(auth.get("expires_at"), str) or not auth["expires_at"]:
            raise VetoStateError("veto_release authorization MUST carry expires_at (default block)")
        if not isinstance(auth.get("target_veto_id"), str) or not auth["target_veto_id"]:
            raise VetoStateError("veto_release authorization MUST carry target_veto_id (default block)")
    if auth.get("expires_at") is not None:
        exp = _parse_ts(auth["expires_at"], "expires_at")
        if exp <= issued:
            raise VetoStateError("expires_at must be after issued_at (default block)")
        if datetime.datetime.now(datetime.timezone.utc) > exp:
            raise VetoStateError("authorization already expired at registration (default block)")
    auth = dict(auth); auth["content_hash"] = authorization_content_hash(auth)
    with _locked(path):
        rp = _registry_path(path); reg = {"authorizations": []}
        if os.path.isfile(rp):
            with open(rp, encoding="utf-8") as f: reg = json.load(f)
        if any(x["authorization_id"] == auth["authorization_id"] for x in reg["authorizations"]):
            raise VetoStateError("authorization_id already registered; single-use")
        reg["authorizations"].append(auth); _atomic_write(rp, reg)
    return auth

def _verify_authorization(path, auth, *, scope, fund_code, target_veto_id=None, used_ids=()):
    if not isinstance(auth, dict):
        raise PermissionError("authorization must be a registered record object, not bare string (default block)")
    rp = _registry_path(path)
    if not os.path.isfile(rp):
        raise PermissionError("no authorization registry; cannot verify (default block)")
    try:
        with open(rp, encoding="utf-8") as f: reg = json.load(f)
    except Exception as e:
        raise PermissionError(f"authorization registry unreadable: {e} (default block)")
    m = [x for x in reg.get("authorizations", []) if x.get("authorization_id") == auth.get("authorization_id")]
    if not m:
        raise PermissionError("authorization_id not in registry; forged/unregistered rejected (default block)")
    r = m[0]
    if canonical(r) != canonical(auth):
        raise PermissionError("authorization fields/hash do not match registered record (default block)")
    if authorization_content_hash(r) != r["content_hash"]:
        raise PermissionError("authorization content_hash invalid (default block)")
    if r["scope"] != scope or normalize_fund_code(r["fund_code"]) != normalize_fund_code(fund_code):
        raise PermissionError("authorization scope/fund_code mismatch (default block)")
    if r["authorizer_id"] == r["reviewer_id"]:
        raise PermissionError("authorizer == reviewer (default block)")
    if r["authorization_id"] in used_ids:
        raise PermissionError("authorization already used; single-use (default block)")
    if target_veto_id is not None and r.get("target_veto_id") != target_veto_id:
        raise PermissionError("authorization target_veto_id mismatch (default block)")
    try: issued = _parse_ts(r.get("issued_at"), "issued_at")
    except VetoStateError as e: raise PermissionError(str(e))
    if scope == "veto_release" and not r.get("expires_at"):
        raise PermissionError("veto_release authorization missing mandatory expires_at (default block)")
    if r.get("expires_at"):
        try: exp = _parse_ts(r["expires_at"], "expires_at")
        except VetoStateError as e: raise PermissionError(str(e))
        if exp <= issued:
            raise PermissionError("expires_at not after issued_at (default block)")
        if datetime.datetime.now(datetime.timezone.utc) > exp:
            raise PermissionError("authorization expired (default block)")
    return r

def _load_state_unlocked(path, verify_anchor=True):
    if not os.path.isfile(path):
        raise VetoStateError(f"veto state file missing: {path} (default block; normal flow must not auto-create GENESIS)")
    try:
        with open(path, encoding="utf-8") as f: data = json.load(f)
    except Exception as e:
        raise VetoStateError(f"veto state unreadable/corrupt: {e} (default block)")
    errs = validate_schema(data, "state.schema.json")  # schema actually participates
    if errs:
        raise VetoStateError(f"veto state schema invalid: {errs} (default block)")
    prev_hash, prev_active, seen = "GENESIS", None, set()
    for i, rec in enumerate(data["records"]):
        def bad(msg): raise VetoStateError(f"veto record[{i}] {msg} (default block)")
        if rec["veto_id"] in seen: bad("duplicate veto_id")
        seen.add(rec["veto_id"])
        if normalize_fund_code(rec["fund_code"]) != normalize_fund_code(data["fund_code"]): bad("fund_code mismatch")
        if rec["action"] not in ACTIONS: bad("illegal action")
        if i == 0 and rec["action"] != "init": bad("first record must be authorized init")
        if i > 0 and rec["action"] == "init": bad("init only as first record")
        if rec["signed"] is not True: bad("signed must be explicitly true")
        if not rec.get("signed_by"): bad("signed_by missing")
        if not rec.get("run_id"): bad("run_id missing")
        if rec["prev_state"] != prev_active: bad("prev_state inconsistent")
        if rec["prev_hash"] != prev_hash: bad("hash chain discontinuous")
        if _record_hash(rec) != rec["record_hash"]: bad("record hash mismatch/tampered")
        try: parse_ts_strict(rec["created_at"], "created_at")
        except Exception: bad("created_at unparseable or timezone missing")
        if rec["action"] == "decision" and prev_active is True and rec["veto_active"] is False:
            bad("ordinary decision deactivated active veto; only release may")
        if rec["action"] == "decision" and rec.get("authorization") is not None:
            bad("decision must not carry release authorization")
        if rec["action"] == "release":
            if prev_active is not True: bad("release without active veto")
            if rec["veto_active"] is not False: bad("release must deactivate")
            if not isinstance(rec.get("authorization"), dict) or not rec["authorization"].get("authorization_id"):
                bad("release without authorization record")
            if not rec.get("reviewer"): bad("release without reviewer")
        prev_hash, prev_active = rec["record_hash"], rec["veto_active"]
    if verify_anchor: _verify_anchor(path, data)
    return data

def load_state(path, verify_anchor=True):
    """Public read under shared lock: never observes state/anchor
    intermediate state while a writer holds the exclusive lock."""
    with _locked(path, exclusive=False):
        return _load_state_unlocked(path, verify_anchor)

def current_veto(path): return load_state(path)["records"][-1]

def initialize_state(path, *, fund_code, authorization, run_id="INIT", signed_by=None,
                     veto_active=True, veto_reasons=("initial state: evidence not yet reviewed",)):
    """Separate explicitly-authorized first init; distinct from recovery."""
    if os.path.isfile(path) or os.path.isfile(_anchor_path(path)):
        raise VetoStateError("state/anchor already exists; init refused (recovery is separate audited process)")
    if not signed_by: raise VetoStateError("init requires explicit signed_by")
    with _locked(path):
        reg = _verify_authorization(path, authorization, scope="veto_state_init", fund_code=fund_code)
        if os.path.isfile(path) or os.path.isfile(_anchor_path(path)): raise VetoStateError("state/anchor appeared concurrently; init refused")
        rec = {"veto_id": f"VETO-{fund_code}-001", "action": "init", "fund_code": fund_code,
               "veto_active": bool(veto_active), "veto_reasons": list(veto_reasons),
               "evidence_ids": [], "run_id": run_id,
               "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "signed": True, "signed_by": signed_by, "prev_state": None,
               "prev_hash": "GENESIS", "authorization": reg, "reviewer": reg["reviewer_id"]}
        rec["record_hash"] = _record_hash(rec)
        data = {"fund_code": fund_code, "records": [rec]}
        _atomic_write(path, data); _write_anchor(path, data)
        _load_state_unlocked(path)  # post-write verify INSIDE lock (fix4 G)
        return rec

def append_decision(path, *, fund_code, veto_active, veto_reasons, evidence_ids, run_id,
                    signed=None, signed_by=None, writer="risk_officer_step",
                    action="decision", authorization=None, reviewer=None):
    """writer = role marker only (software logic, not identity authentication).
    signed must be explicitly True with signed_by. Missing file -> block."""
    if writer != "risk_officer_step":
        raise PermissionError(f"writer '{writer}' forbidden by software logic; chair is read-only")
    if signed is not True: raise VetoStateError("signed must be explicitly True; missing/false blocks")
    if not isinstance(signed_by, str) or not signed_by:
        raise VetoStateError("signed_by identity required; missing blocks")
    if action not in ("decision", "release"):
        raise VetoStateError(f"illegal action {action!r}; init uses initialize_state()")
    if not os.path.isfile(path):
        raise VetoStateError("veto state file missing (default block); no auto-GENESIS; authorized initialize_state() or audited recovery required")
    with _locked(path):  # concurrent appends serialized; no lost records
        data = _load_state_unlocked(path)
        if normalize_fund_code(data["fund_code"]) != normalize_fund_code(fund_code): raise VetoStateError("fund_code mismatch")
        prev = data["records"][-1]
        if action == "decision" and prev["veto_active"] is True and not veto_active:
            raise PermissionError("ordinary decision cannot deactivate active historical veto; only verified release may")
        auth_record = None
        if action == "release":
            if prev["veto_active"] is not True: raise PermissionError("no active veto to release")
            used = [r["authorization"]["authorization_id"] for r in data["records"]
                    if isinstance(r.get("authorization"), dict)]
            auth_record = _verify_authorization(path, authorization, scope="veto_release",
                fund_code=fund_code, target_veto_id=prev["veto_id"], used_ids=used)
            if reviewer != auth_record["reviewer_id"]:
                raise PermissionError("reviewer does not match registered authorization")
            veto_active = False
        rec = {"veto_id": f"VETO-{fund_code}-{len(data['records'])+1:03d}", "action": action,
               "fund_code": fund_code, "veto_active": bool(veto_active),
               "veto_reasons": list(veto_reasons), "evidence_ids": list(evidence_ids),
               "run_id": run_id, "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "signed": True, "signed_by": signed_by, "prev_state": prev["veto_active"],
               "prev_hash": prev["record_hash"], "authorization": auth_record, "reviewer": reviewer}
        rec["record_hash"] = _record_hash(rec); data["records"].append(rec)
        try: _atomic_write(path, data); _write_anchor(path, data)
        except Exception as e: raise VetoStateError(f"veto state write failed, flow must stop: {e}")
        # fix4 G: post-write verification INSIDE the exclusive lock, before
        # any other process can append/replace anchor. Previously this ran
        # after lock release and raced a concurrent writer (flaky G).
        verified = _load_state_unlocked(path)
        if verified["records"][-1]["record_hash"] != rec["record_hash"]:
            raise VetoStateError("post-write verification: tail record mismatch (default block)")
        return rec
