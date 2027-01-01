# fix5 code full

===== scripts/common.py =====
"""Shared constants/utilities. Rules authority: ../SKILL.md"""
import hashlib, json, os
DECISION_STATES = ["ADD_RESEARCH", "REDUCE_RESEARCH", "HOLD_OBSERVE", "DEFER_DECISION"]
LABELS_ZH = {"ADD_RESEARCH": "加仓研究", "REDUCE_RESEARCH": "减仓研究",
             "HOLD_OBSERVE": "继续持有观察", "DEFER_DECISION": "暂缓决策"}
ROLES = ["bull", "bear", "rebuttal", "audit", "risk", "chair"]
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def sha256_text(s): return hashlib.sha256(s.encode("utf-8")).hexdigest()
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""): h.update(chunk)
    return h.hexdigest()
def canonical(obj): return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
def load_config(path=None):
    import yaml
    with open(path or os.path.join(SKILL_DIR, "config/defaults.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)
def validate_schema(instance, schema_name):
    """Return list of error strings (empty = valid). Illegal enum/missing/type -> errors."""
    try:
        import jsonschema
    except ImportError:
        return ["jsonschema not available; cannot validate"]
    with open(os.path.join(SKILL_DIR, "schemas", schema_name), encoding="utf-8") as f:
        schema = json.load(f)
    v = jsonschema.Draft7Validator(schema)
    return [f"{list(e.path)}: {e.message}" for e in sorted(v.iter_errors(instance), key=str)]


# ---- fix5: strict dates, research identity normalization, peak clock ----
import datetime as _dt, re as _re, unicodedata as _ud
def parse_date_strict(v, name="date"):
    """Strict YYYY-MM-DD real calendar date; anything else raises (no
    string-compare fallback, no default pass)."""
    if not isinstance(v, str) or not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError(f"{name} must be strict YYYY-MM-DD, got {v!r}")
    try: return _dt.date.fromisoformat(v)
    except ValueError: raise ValueError(f"{name} not a real calendar date: {v!r}")
def parse_ts_strict(v, name="timestamp"):
    """ISO timestamp WITH explicit timezone required; naive = ambiguous, reject."""
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{name} must be ISO timestamp string, got {v!r}")
    s = v.strip().replace("Z", "+00:00") if v.strip().endswith("Z") else v.strip()
    try: t = _dt.datetime.fromisoformat(s)
    except ValueError: raise ValueError(f"{name} unparseable: {v!r}")
    if t.tzinfo is None:
        raise ValueError(f"{name} lacks explicit timezone (ambiguous, default block): {v!r}")
    return t
def normalize_fund_code(code):
    s = _ud.normalize("NFKC", str(code or "")).strip().upper()
    s = _re.sub(r"[\s\u200b-]", "", s)
    return s.zfill(6) if s.isdigit() else s
def normalize_research_key(key, aliases=None):
    """Canonical research identity: NFKC, casefold, whitespace/zero-width
    removed, separator variants unified, numeric fund code zero-padded,
    configured aliases mapped. Changing spelling cannot reset budget/veto."""
    s = _ud.normalize("NFKC", str(key or "")).strip().casefold()
    s = _re.sub(r"[\s\u200b\u3000]+", "", s)
    s = _re.sub(r"[/|_\\]+", ":", s)
    s = _re.sub(r":{2,}", ":", s).strip(":")
    parts = s.split(":")
    if parts and parts[0].isdigit(): parts[0] = parts[0].zfill(6)
    s = ":".join(parts)
    if aliases:
        amap = {}
        for a, c in aliases.items():
            aa = _ud.normalize("NFKC", str(a)).strip().casefold()
            aa = _re.sub(r"[\s\u200b\u3000]+", "", aa)
            amap[aa] = c
        if s in amap: s = normalize_research_key(amap[s])
        elif parts and parts[0] in amap:
            s = normalize_research_key(amap[parts[0]] + ":" + ":".join(parts[1:]))
    if not s: raise ValueError("research_key empty after normalization")
    return s
def is_peak_time(when, holidays=()):
    """DeepSeek peak: Asia/Shanghai weekday 09-12,14-18, excl. holidays.
    Naive datetime treated as Asia/Shanghai wall time."""
    try:
        from zoneinfo import ZoneInfo
        sh = ZoneInfo("Asia/Shanghai")
    except Exception:
        sh = _dt.timezone(_dt.timedelta(hours=8))
    t = when.replace(tzinfo=sh) if when.tzinfo is None else when.astimezone(sh)
    if t.weekday() >= 5: return False
    hol = {str(h) for h in (holidays or ())}
    if t.date().isoformat() in hol: return False
    return (9 <= t.hour < 12) or (14 <= t.hour < 18)

===== scripts/ledger.py =====
"""Persistent, cross-process-atomic budget ledger keyed by research objective.

Concurrency model (stage3 supplementary fix):
- Every mutation (reserve / settle / release / hold / charge / recovery) is a
  read-modify-write of the LATEST persisted store performed entirely inside
  an exclusive file lock. No instance ever writes back a stale in-memory
  snapshot, so concurrent processes sharing one research_key share one
  budget and cannot overwrite each other's spending or reservations.
- Reservations are PERSISTED (status active/orphaned/held), not memory-only.
  A process that dies after reserving leaves the reservation occupying
  budget; on next load it is identified (dead pid) and marked "orphaned"
  (still occupying,挂账) -- never silently dropped. It is freed only by an
  explicit release_reservation() or TTL sweep, both recorded in
  reservation_history.
- Same fund + same research objective: retries/restarts/split runs/new
  run_id accumulate against the SAME budget. Pre-call reservation, post-call
  settlement at actual tokens. Pricing from config only, validated;
  invalid/expired pricing refuses calls (never assume zero cost).
- Without store_path the ledger is memory-only: single-process use only,
  documented as such; run_research always passes a store path.
- Money accumulation uses INTEGER micro-CNY (1 CNY = 1,000,000 micro)
  derived via Decimal pricing (fix4 F4); float *_cny fields are display
  mirrors synced from micro integers, avoiding float accumulation drift.
  Budget rules unchanged.
- Public reads (total_spent/role_spent/entries/run_ids/reservations) are
  LIVE: re-read latest persisted store under lock (F4). cached_* are the
  possibly-stale in-memory mirror, explicitly not the live ledger.
"""
import contextlib, copy, datetime, fcntl, json, math, os, uuid
from decimal import Decimal, ROUND_HALF_UP
from common import normalize_research_key, parse_date_strict, is_peak_time

class BudgetExceeded(Exception): pass
class PricingError(Exception): pass

def _now(): return datetime.datetime.now(datetime.timezone.utc)
def _num(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise PricingError(f"pricing/budget field {name} must be a finite number, got {v!r}")
    return float(v)
def _pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0: return False
    try: os.kill(pid, 0); return True
    except ProcessLookupError: return False
    except PermissionError: return True
    except OSError: return False

MICRO = 1_000_000
def _to_micro(cny):
    return int((Decimal(str(cny)) * MICRO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
def _from_micro(m): return m / MICRO

class Ledger:
    def __init__(self, config, run_id, store_path=None, research_key=None, now_fn=None):
        self._now_fn = now_fn or (lambda: datetime.datetime.now(datetime.timezone.utc))
        b = config.get("budget_cny") or {}
        self.total_limit = _num(b.get("total_per_run"), "total_per_run")
        self.role_limits = {k: _num(v, f"roles.{k}") for k, v in (b.get("roles") or {}).items()}
        if self.total_limit <= 0 or not self.role_limits or any(v <= 0 for v in self.role_limits.values()):
            raise PricingError("budget config incomplete/non-positive")
        if abs(sum(self.role_limits.values()) - self.total_limit) > 1e-9:
            raise PricingError("role budgets must sum to global budget")
        self.reservation_ttl_s = _num(b.get("reservation_ttl_seconds", 3600), "reservation_ttl_seconds")
        if self.reservation_ttl_s <= 0: raise PricingError("reservation_ttl_seconds must be positive")
        p = config.get("pricing_cny_per_million_tokens") or {}
        for k in ("input_offpeak", "output_offpeak", "peak_multiplier"):
            v = _num(p.get(k), k)
            if v <= 0: raise PricingError(f"pricing field {k} must be positive")
        if _num(p["peak_multiplier"], "peak_multiplier") < 1:
            raise PricingError("peak_multiplier must be >= 1")
        if not p.get("verified_at"):
            raise PricingError("pricing verified_at missing; refusing to assume zero cost")
        try: verified = parse_date_strict(p["verified_at"], "pricing verified_at")
        except Exception: raise PricingError("pricing verified_at not strict YYYY-MM-DD real date; refusing call")
        max_age = _num(p.get("valid_days", 90), "valid_days")
        if max_age <= 0: raise PricingError("pricing valid_days must be positive")
        age = (self._now_fn().date() - verified).days
        if age < 0 or age > max_age:
            raise PricingError(f"pricing expired/stale: verified_at={verified} age={age}d > valid_days={max_age}; refusing call")
        self.pricing = p
        self.provider_ref = (config.get("model") or {}).get("provider_ref")
        self.run_id = run_id
        self.research_key = normalize_research_key(
            research_key or run_id,
            aliases=(config.get("research_identity") or {}).get("aliases"))
        self.holidays = p.get("holidays") or []
        self.store_path = store_path
        self.failures = []
        # in-memory mirror (authoritative copy is the persisted store)
        self._mem = self._blank()
        if store_path:
            with self._locked():
                store = self._load_all()
                rec = self._absorb_variants(store)
                self._recover(rec)  # mark dead-pid reservations orphaned (still occupying)
                if run_id not in rec["run_ids"]: rec["run_ids"].append(run_id)
                store[self.research_key] = rec; self._save_all(store); self._mem = rec
        else:
            self._mem["run_ids"] = [run_id]

    # ---- store primitives (callers hold the lock) ----
    def _blank(self):
        return {"total_spent_cny": 0.0, "total_spent_micro": 0,
                "role_spent_cny": {r: 0.0 for r in self.role_limits},
                "role_spent_micro": {r: 0 for r in self.role_limits},
                "entries": [], "run_ids": [], "reservations": {},
                "reservation_history": [], "updated_at": _now().isoformat()}
    @contextlib.contextmanager
    def _locked(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.store_path)), exist_ok=True)
        with open(self.store_path + ".lock", "a+") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try: yield
            finally: fcntl.flock(lf, fcntl.LOCK_UN)
    def _load_all(self):
        if not os.path.isfile(self.store_path): return {}
        with open(self.store_path, encoding="utf-8") as f: return json.load(f)
    def _save_all(self, store):
        tmp = f"{self.store_path}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, self.store_path)
    def _migrate_micro(self, rec):
        """Backfill integer micro fields for pre-fix4 records; sync floats."""
        if "total_spent_micro" not in rec:
            rec["total_spent_micro"] = _to_micro(rec.get("total_spent_cny", 0.0))
        rm = rec.setdefault("role_spent_micro", {})
        for r in self.role_limits:
            if r not in rm:
                rm[r] = _to_micro(rec.get("role_spent_cny", {}).get(r, 0.0))
        for r in rec.get("reservations", {}).values():
            if "amount_micro" not in r:
                r["amount_micro"] = _to_micro(r.get("amount", 0.0))
        self._sync_floats(rec)
    @staticmethod
    def _sync_floats(rec):
        rec["total_spent_cny"] = _from_micro(rec["total_spent_micro"])
        rec["role_spent_cny"] = {r: _from_micro(m)
                                 for r, m in rec["role_spent_micro"].items()}
    def _recover(self, rec):
        self._migrate_micro(rec)
        """Identify unfinished reservations from dead processes: mark orphaned,
        keep occupying budget (挂账), record event. Never silently drop."""
        for rid, r in rec.get("reservations", {}).items():
            if r.get("status") == "active" and not _pid_alive(r.get("pid")):
                r["status"] = "orphaned"; r["orphaned_at"] = _now().isoformat()
                rec.setdefault("reservation_history", []).append(
                    {"reservation_id": rid, "event": "orphaned_detected",
                     "role": r["role"], "amount_cny": r["amount"], "at": r["orphaned_at"],
                     "note": "owner process gone; reservation still occupies budget until explicit release or TTL sweep"})
    def _atomic(self, fn):
        """Run fn(record)->result as lock-held read-modify-write on latest store.
        fn may raise after mutating (e.g. hard-stop accounting): mutations are
        still persisted before the exception propagates."""
        if not self.store_path:
            result = fn(self._mem); return result
        with self._locked():
            store = self._load_all()
            rec = self._absorb_variants(store)
            self._recover(rec)
            try:
                result = fn(rec)
            except BaseException:
                rec["updated_at"] = _now().isoformat()
                store[self.research_key] = rec; self._save_all(store); self._mem = rec
                raise
            rec["updated_at"] = _now().isoformat()
            store[self.research_key] = rec; self._save_all(store); self._mem = rec
            return result
    def _fresh(self):
        if self.store_path:
            with self._locked():
                store = self._load_all(); rec = store.get(self.research_key) or self._blank()
                self._recover(rec); store[self.research_key] = rec
                self._save_all(store); self._mem = rec
        return self._mem

    def _absorb_variants(self, store):
        """fix5 F5-5: merge any legacy spelling-variant keys of this
        research identity into the canonical key (spent/reservations/
        entries/run_ids union), deleting variants. Changing key spelling
        cannot reset budget."""
        rec = store.get(self.research_key) or self._blank()
        self._migrate_micro(rec)
        for k in list(store):
            if k == self.research_key: continue
            try: nk = normalize_research_key(k)
            except Exception: continue
            if nk != self.research_key: continue
            other = store.pop(k); self._migrate_micro(other)
            rec["total_spent_micro"] += other["total_spent_micro"]
            for r, m in other["role_spent_micro"].items():
                rec["role_spent_micro"][r] = rec["role_spent_micro"].get(r, 0) + m
            rec["entries"] += other.get("entries", [])
            rec["reservations"].update(other.get("reservations", {}))
            rec["reservation_history"] = rec.get("reservation_history", []) + other.get("reservation_history", [])
            for rid in other.get("run_ids", []):
                if rid not in rec["run_ids"]: rec["run_ids"].append(rid)
            if other.get("budget_frozen"): rec["budget_frozen"] = other["budget_frozen"]
        self._sync_floats(rec)
        return rec
    def peak_now(self, peak=None):
        """fix5 F5-1: peak=None -> auto by injected clock (Asia/Shanghai
        weekday 9-12/14-18 excl holidays); explicit bool = caller override
        recorded as such."""
        if peak is not None: return bool(peak), "caller_override"
        return is_peak_time(self._now_fn(), self.holidays), "auto_clock"
    # ---- public reads: LIVE (F4) ----
    # total_spent / role_spent / entries / run_ids / reservations always
    # re-read the latest persisted store under the cross-process lock, so an
    # older instance never reports a stale snapshot as the current ledger
    # after another instance/process commits. Returned containers are deep
    # copies. cached_* below expose the in-memory mirror explicitly as
    # possibly-stale cache; callers must not treat them as the live ledger.
    @property
    def total_spent(self): return self._fresh()["total_spent_cny"]
    @property
    def role_spent(self): return copy.deepcopy(self._fresh()["role_spent_cny"])
    @property
    def entries(self): return copy.deepcopy(self._fresh()["entries"])
    @property
    def run_ids(self): return list(self._fresh()["run_ids"])
    @property
    def reservations(self): return copy.deepcopy(self._fresh().get("reservations", {}))
    @property
    def cached_total_spent(self): return self._mem["total_spent_cny"]
    @property
    def cached_role_spent(self): return copy.deepcopy(self._mem["role_spent_cny"])
    @property
    def cached_entries(self): return copy.deepcopy(self._mem["entries"])

    def cost_micro(self, input_tokens, output_tokens, peak=None):
        peak, _src = self.peak_now(peak)
        if input_tokens < 0 or output_tokens < 0: raise PricingError("token counts negative")
        mult = Decimal(str(self.pricing["peak_multiplier"])) if peak else Decimal(1)
        cny = (Decimal(input_tokens) * Decimal(str(self.pricing["input_offpeak"])) +
               Decimal(output_tokens) * Decimal(str(self.pricing["output_offpeak"]))) \
              / Decimal(1_000_000) * mult
        return int((cny * MICRO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    def cost(self, input_tokens, output_tokens, peak=None):
        return _from_micro(self.cost_micro(input_tokens, output_tokens, peak))
    @staticmethod
    def _reserved_micro(rec, role=None):
        return sum(r.get("amount_micro", _to_micro(r.get("amount", 0.0)))
                   for r in rec.get("reservations", {}).values()
                   if r.get("status") in ("active", "orphaned", "held")
                   and (role is None or r["role"] == role))
    def _remaining_micro(self, rec, role=None):
        g = _to_micro(self.total_limit) - rec["total_spent_micro"] - self._reserved_micro(rec)
        if role is None: return g
        return min(g, _to_micro(self.role_limits[role])
                   - rec["role_spent_micro"][role] - self._reserved_micro(rec, role))
    def _remaining(self, rec, role=None):
        return _from_micro(self._remaining_micro(rec, role))
    def remaining(self, role=None):
        return self._remaining(self._fresh(), role)

    # ---- operations ----
    def reserve(self, role, est_input_tokens, est_output_tokens, peak=None):
        """Persisted pre-call reservation, serialized across processes.
        Raises BEFORE any model call if the shared remaining budget is short."""
        if role not in self.role_limits: raise BudgetExceeded(f"unknown role {role}")
        peak, peak_source = self.peak_now(peak)
        est_micro = self.cost_micro(est_input_tokens, est_output_tokens, peak)
        est = _from_micro(est_micro)
        rid = uuid.uuid4().hex[:12]
        def fn(rec):
            if rec.get("budget_frozen"):
                raise BudgetExceeded(
                    f"budget frozen after over-reservation/over-limit settlement "
                    f"({rec['budget_frozen']}); no further model calls until "
                    "explicit authorized review clears it; model NOT called")
            rem = self._remaining(rec, role)
            if est_micro > self._remaining_micro(rec, role):
                raise BudgetExceeded(
                    f"pre-call reservation refused for {role}: estimated {est:.4f} CNY > "
                    f"remaining {rem:.4f} CNY (role limit {self.role_limits[role]}, "
                    f"global limit {self.total_limit}, research_key={self.research_key}); model NOT called")
            rec.setdefault("reservations", {})[rid] = {
                "role": role, "amount": est, "amount_micro": est_micro,
                "run_id": self.run_id, "pid": os.getpid(),
                "status": "active", "created_at": _now().isoformat(),
                "est_input_tokens": est_input_tokens, "est_output_tokens": est_output_tokens,
                "peak": peak, "peak_source": peak_source}
            return rid
        return self._atomic(fn)

    def settle(self, reservation_id, role, *, model, input_tokens, output_tokens,
               finish_reason, duration_s=0.0, peak=None, attempt=1):
        def fn(rec):
            r = rec.get("reservations", {}).pop(reservation_id, None)
            if r is None or r["role"] != role:
                raise BudgetExceeded("settle without matching persisted reservation")
            rec.setdefault("reservation_history", []).append(
                {"reservation_id": reservation_id, "event": "settled", "role": role,
                 "amount_cny": r["amount"], "at": _now().isoformat()})
            return self._record(rec, role, model=model, input_tokens=input_tokens,
                                output_tokens=output_tokens, finish_reason=finish_reason,
                                duration_s=duration_s, peak=peak, attempt=attempt,
                                reserved_amount=r["amount"], reserved_micro=r.get("amount_micro"))
        return self._atomic(fn)

    def release_reservation(self, reservation_id, reason="explicit release"):
        """Explicitly free a reservation (incl. orphaned/held). Recorded."""
        def fn(rec):
            r = rec.get("reservations", {}).pop(reservation_id, None)
            if r is None: raise BudgetExceeded(f"release of unknown reservation {reservation_id}")
            rec.setdefault("reservation_history", []).append(
                {"reservation_id": reservation_id, "event": "released", "role": r["role"],
                 "amount_cny": r["amount"], "prior_status": r.get("status"),
                 "reason": reason, "at": _now().isoformat()})
            return r
        return self._atomic(fn)

    def hold_reservation(self, reservation_id, reason):
        """Provider error/timeout with unknown usage: keep occupying budget
        (never assume free) until reconciled/released explicitly."""
        def fn(rec):
            r = rec.get("reservations", {}).get(reservation_id)
            if r is None: raise BudgetExceeded(f"hold of unknown reservation {reservation_id}")
            r["status"] = "held"; r["held_reason"] = reason; r["held_at"] = _now().isoformat()
            rec.setdefault("reservation_history", []).append(
                {"reservation_id": reservation_id, "event": "held_unknown_usage",
                 "role": r["role"], "amount_cny": r["amount"], "reason": reason, "at": r["held_at"]})
            return r
        return self._atomic(fn)

    def sweep_expired_reservations(self, now=None):
        """TTL-expire orphaned reservations only; active/held never auto-freed."""
        now = now or _now()
        def fn(rec):
            freed = []
            for rid, r in list(rec.get("reservations", {}).items()):
                if r.get("status") != "orphaned": continue
                try: created = datetime.datetime.fromisoformat(r["created_at"])
                except Exception: continue
                if (now - created).total_seconds() > self.reservation_ttl_s:
                    del rec["reservations"][rid]; freed.append(rid)
                    rec.setdefault("reservation_history", []).append(
                        {"reservation_id": rid, "event": "ttl_expired_released",
                         "role": r["role"], "amount_cny": r["amount"], "at": now.isoformat()})
            return freed
        return self._atomic(fn)

    def charge(self, role, *, model, input_tokens, output_tokens, finish_reason,
               duration_s=0.0, peak=None, attempt=1):
        """Direct charge (accounting tests); run flow uses reserve+settle."""
        if role not in self.role_limits: raise BudgetExceeded(f"unknown role {role}")
        return self._atomic(lambda rec: self._record(
            rec, role, model=model, input_tokens=input_tokens, output_tokens=output_tokens,
            finish_reason=finish_reason, duration_s=duration_s, peak=peak, attempt=attempt))

    def _record(self, rec, role, *, model, input_tokens, output_tokens, finish_reason,
                duration_s, peak, attempt, reserved_amount=0.0, reserved_micro=None):
        peak, peak_source = self.peak_now(peak)
        c_micro = self.cost_micro(input_tokens, output_tokens, peak)
        r_micro = reserved_micro if reserved_micro is not None else _to_micro(reserved_amount)
        entry = {"run_id": self.run_id, "research_key": self.research_key, "role": role,
                 "model": model, "provider_ref": self.provider_ref,
                 "input_tokens": input_tokens, "output_tokens": output_tokens,
                 "cost_cny": _from_micro(c_micro), "cost_micro": c_micro,
                 "reserved_cny": _from_micro(r_micro), "reserved_micro": r_micro,
                 "over_reservation_cny": _from_micro(max(0, c_micro - r_micro)),
                 "finish_reason": finish_reason, "duration_s": duration_s, "attempt": attempt,
                 "peak": peak, "peak_source": peak_source,
                 "at": _now().isoformat()}
        rec["entries"].append(entry)
        rec["role_spent_micro"][role] += c_micro; rec["total_spent_micro"] += c_micro
        self._sync_floats(rec)
        if c_micro > r_micro and r_micro > 0:
            rec["budget_frozen"] = {
                "reason": "actual cost exceeded pre-call reservation",
                "role": role, "over_micro": c_micro - r_micro,
                "at": _now().isoformat(),
                "note": "hard stop: subsequent reservations refused until explicit authorized review"}
        if rec["total_spent_micro"] > _to_micro(self.total_limit) or \
                rec["role_spent_micro"][role] > _to_micro(self.role_limits[role]):
            rec.setdefault("budget_frozen", {
                "reason": "settlement exceeded role/global limit", "role": role,
                "at": _now().isoformat(),
                "note": "hard stop: subsequent reservations refused"})
        if rec["total_spent_micro"] > _to_micro(self.total_limit):
            raise BudgetExceeded(f"global budget exceeded: {rec['total_spent_cny']:.4f} > {self.total_limit} CNY (research_key={self.research_key}); hard stop, actual cost recorded")
        if rec["role_spent_micro"][role] > _to_micro(self.role_limits[role]):
            raise BudgetExceeded(f"role {role} budget exceeded: {rec['role_spent_cny'][role]:.4f} > {self.role_limits[role]} CNY; no borrowing; hard stop, actual cost recorded")
        return entry

    def summary(self):
        rec = self._fresh()
        return {"run_id": self.run_id, "research_key": self.research_key, "run_ids": rec["run_ids"],
                "total_limit_cny": self.total_limit, "total_spent_cny": round(rec["total_spent_cny"], 6),
                "total_spent_micro": rec["total_spent_micro"],
                "role_spent_micro": dict(rec["role_spent_micro"]),
                "role_limits_cny": self.role_limits,
                "role_spent_cny": {k: round(v, 6) for k, v in rec["role_spent_cny"].items()},
                "active_reservations": rec.get("reservations", {}),
                "reservation_history": rec.get("reservation_history", []),
                "entries": rec["entries"], "failures": self.failures,
                "budget_frozen": rec.get("budget_frozen")}

===== scripts/run_research.py =====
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

===== scripts/audit_citations.py =====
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

===== scripts/veto_state.py =====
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

===== config/defaults.yaml =====
# Fund Investment Research V0.1 默认配置（参数化，禁止写死在提示词/代码中）
version: "0.1.0-stage3-fix5"
# 模型与连接器：只存引用名，实际路径/凭证由运行时连接器解析，提示词只用 {{model_name}}/{{connector_ref}}
model:
  provider_ref: "deepseek"          # 连接器引用名，非路径
  connector_ref: "custom.deepseek"  # 运行时解析 helper，禁止在提示词写死路径
  name: "deepseek-flash"
  max_output_tokens: 8000
# 价格表（元/百万 token）：会变，调用前核对；费用报告折合人民币。仅存配置，提示词不引用具体价格
pricing_cny_per_million_tokens:
  input_offpeak: 1.0
  output_offpeak: 4.0
  peak_multiplier: 2.0
  peak_hours: "工作日 9-12,14-18"
  peak_timezone: "Asia/Shanghai"  # fix5: auto判定,节假日全天空闲价
  holidays: []  # 法定节假日 YYYY-MM-DD 清单,须人工维护;为空时仅按周末判定
  verified_at: "2027-01-01"
  valid_days: 90  # 过期拒绝调用，须复核价格后更新 verified_at
# 预算：同一基金同一研究目标累计硬上限 ¥1（持久化账本）；重试/重启/拆分/new run_id 不重置；各角色独立不得挪用；调用前预留、调用后结算
budget_cny:
  total_per_run: 1.0
  roles:
    bull: 0.20
    bear: 0.20
    rebuttal: 0.20
    audit: 0.15
    risk: 0.10
    chair: 0.15
  hard_stop_on_exceed: true
  retry_counts_into_original_run: true
  reservation_ttl_seconds: 3600  # 孤儿预留(进程已死)超过此秒数才可TTL释放;active/held永不自动释放
retry:
  on_truncation_finish_reason_length: 1
# 主席四选一机器枚举（中文说明分离，门禁只认机器字段）
decision_states: ["ADD_RESEARCH", "REDUCE_RESEARCH", "HOLD_OBSERVE", "DEFER_DECISION"]
decision_state_labels_zh:
  ADD_RESEARCH: "加仓研究"
  REDUCE_RESEARCH: "减仓研究"
  HOLD_OBSERVE: "继续持有观察"
  DEFER_DECISION: "暂缓决策"
# 路径模板（运行时注入，提示词用 {{input_*}}/{{output_path}} 占位）
paths:
  run_dir_template: "runs/{{run_id}}/"
  veto_state_template: "{{project_dir}}/veto-state.json"  # 项目区，只读导入历史、仅风险官步骤可写新裁决
  evidence_index_template: "runs/{{run_id}}/evidence-index.json"
# 运行时参数清单（编排脚本注入提示词）
runtime_params: ["fund_code", "fund_name", "cutoff_date", "run_id", "model_name", "connector_ref",
  "role_budget_cny", "global_budget_cny", "input_common_data", "input_evidence_bull",
  "input_evidence_bear", "input_bull_opening", "input_bear_opening", "input_rebuttal",
  "input_audit", "input_evidence_index", "input_risk_decision", "input_veto_state", "output_path"]
boundaries:
  read_only: true
  broker_connection: false
  trade_execution: false
  trade_instructions: false
research_identity:
  aliases: {}  # fix5 F5-5: 别名->规范身份映射,换键不得重置预算/否决约束

===== schemas/evidence.schema.json =====
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "Evidence",
  "type": "object",
  "required": [
    "id",
    "claim",
    "source_original",
    "stat_period",
    "disclosure_date",
    "available_date",
    "caliber",
    "grade",
    "revision_status",
    "missing_estimate_mark"
  ],
  "properties": {
    "id": {
      "type": "string",
      "pattern": "^[BSC][0-9]+$"
    },
    "claim": {
      "type": "string"
    },
    "source_original": {
      "type": "string"
    },
    "source_url": {
      "type": "string"
    },
    "stat_period": {
      "type": "string"
    },
    "disclosure_date": {
      "type": "string",
      "pattern": "^\\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$",
      "description": "strict YYYY-MM-DD real calendar date (fix5; program also parses)"
    },
    "available_date": {
      "type": "string",
      "pattern": "^\\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$",
      "description": "strict YYYY-MM-DD real calendar date (fix5; program also parses)"
    },
    "caliber": {
      "type": "string"
    },
    "grade": {
      "enum": [
        "已核实事实",
        "有条件成立",
        "第三方转述",
        "缺失数据",
        "推测或模型判断"
      ]
    },
    "reprint_chain": {
      "type": "array",
      "items": {
        "type": "string"
      }
    },
    "revision_status": {
      "enum": [
        "原始值",
        "已修订",
        "待修订"
      ]
    },
    "missing_estimate_mark": {
      "enum": [
        "无",
        "缺失",
        "估算"
      ]
    }
  }
}

===== tests/test_stage3_fix5.py =====
#!/usr/bin/env python3
"""fix5 tests: F5-1..F5-6 positive/negative/boundary + cross-impact."""
import copy, datetime, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from common import (load_config, validate_schema, parse_date_strict,
    parse_ts_strict, normalize_research_key, normalize_fund_code, is_peak_time)
from ledger import Ledger, BudgetExceeded, PricingError
import veto_state
from audit_citations import raw_text_audit_evidence, audit_claims

CFG = load_config()
SH = datetime.timezone(datetime.timedelta(hours=8))
def at(y,mo,d,h,mi=0): return datetime.datetime(y,mo,d,h,mi,tzinfo=SH)
# 2027-01-04 is Monday
class F51Peak(unittest.TestCase):
    def test_auto_peak_weekday(self):
        self.assertTrue(is_peak_time(at(2027,1,4,9,0)))
        self.assertTrue(is_peak_time(at(2027,1,4,11,59)))
        self.assertFalse(is_peak_time(at(2027,1,4,12,0)))
        self.assertTrue(is_peak_time(at(2027,1,4,14,0)))
        self.assertFalse(is_peak_time(at(2027,1,4,18,0)))
        self.assertFalse(is_peak_time(at(2027,1,4,8,59)))
    def test_weekend_holiday_utc(self):
        self.assertFalse(is_peak_time(at(2027,1,2,10,0)))  # Saturday
        self.assertFalse(is_peak_time(at(2027,1,4,10,0), holidays=["2027-01-04"]))
        utc = datetime.datetime(2027,1,4,2,0,tzinfo=datetime.timezone.utc)  # 10:00 SH
        self.assertTrue(is_peak_time(utc))
    def test_ledger_auto_and_override(self):
        led = Ledger(CFG,"R",now_fn=lambda: at(2027,1,4,10,0))
        self.assertEqual(led.cost(1000000,0), 2.0)       # auto peak
        self.assertEqual(led.cost(1000000,0,peak=False), 1.0)  # override
        led2 = Ledger(CFG,"R",now_fn=lambda: at(2027,1,4,20,0))
        self.assertEqual(led2.cost(1000000,0), 1.0)      # auto offpeak
class F52Reserve(unittest.TestCase):
    def test_over_reservation_freezes(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="022459:x")
            rid=led.reserve("bull",1000,1000,peak=False)
            e=led.settle(rid,"bull",model="m",input_tokens=50000,output_tokens=10000,
                         finish_reason="stop",peak=False)
            self.assertGreater(e["over_reservation_cny"],0)
            self.assertTrue(led.summary()["budget_frozen"])
            with self.assertRaises(BudgetExceeded): led.reserve("bear",100,100,peak=False)
            # freeze persists across restart / new run_id
            led2=Ledger(CFG,"R2",store_path=d+"/l.json",research_key="022459:x")
            with self.assertRaises(BudgetExceeded): led2.reserve("bear",100,100,peak=False)
    def test_within_reservation_not_frozen(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="022459:x")
            rid=led.reserve("bull",10000,10000,peak=False)
            led.settle(rid,"bull",model="m",input_tokens=1000,output_tokens=1000,
                       finish_reason="stop",peak=False)
            self.assertIsNone(led.summary()["budget_frozen"])
            self.assertTrue(led.reserve("bear",100,100,peak=False))
    def test_over_global_freezes(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="022459:x")
            with self.assertRaises(BudgetExceeded):
                led.charge("bull",model="m",input_tokens=10_000_000,output_tokens=0,
                           finish_reason="stop",peak=False)
            with self.assertRaises(BudgetExceeded): led.reserve("bear",100,100,peak=False)
class F53Dates(unittest.TestCase):
    def test_strict_date(self):
        self.assertEqual(str(parse_date_strict("2026-12-31")),"2026-12-31")
        for bad in ["2026-13-01","2026-02-30","2026-9-1","2026/12/31","",None,20261231]:
            with self.assertRaises(ValueError): parse_date_strict(bad)
    def test_ts_requires_tz(self):
        self.assertIsNotNone(parse_ts_strict("2027-01-01T00:00:00+08:00"))
        self.assertIsNotNone(parse_ts_strict("2027-01-01T00:00:00Z"))
        for bad in ["2027-01-01T00:00:00","2027-13-01T00:00:00+00:00","garbage"]:
            with self.assertRaises(ValueError): parse_ts_strict(bad)
    def test_schema_and_pricing_reject(self):
        ev={"id":"B1","claim":"x","source_original":"s","stat_period":"2026",
            "disclosure_date":"2026-13-45","available_date":"2026-99-99","caliber":"c",
            "grade":"已核实事实","revision_status":"原始值","missing_estimate_mark":"无"}
        self.assertTrue(validate_schema(ev,"evidence.schema.json"))
        cfg=copy.deepcopy(CFG); cfg["pricing_cny_per_million_tokens"]["verified_at"]="2027-02-30"
        with self.assertRaises(PricingError): Ledger(cfg,"R")
    def test_naive_expires_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            p=d+"/v.json"
            with self.assertRaises(veto_state.VetoStateError):
                veto_state.register_authorization(p,{
                    "authorization_id":"A1","authorizer_id":"a","reviewer_id":"b",
                    "scope":"veto_release","fund_code":"022459","target_veto_id":"V1",
                    "issued_at":"2027-01-01T00:00:00","expires_at":"2099-01-01T00:00:00"})
class F54RawAudit(unittest.TestCase):
    def test_evidence_hashes_no_raw(self):
        claims=[{"claim_id":"C1","text":"passed claim alpha","evidence_ids":["B1"],"core":True},
                {"claim_id":"C2","text":"quarantined secret beta","evidence_ids":["B9"],"core":True}]
        ev=[{"id":"B1"}]
        res=audit_claims(claims,ev)
        raw={"bull":"passed claim alpha full","bear":"quarantined secret beta full","rebuttal":"r"}
        out=raw_text_audit_evidence(res,claims,raw)
        self.assertEqual(set(out["reports"]),{"bull","bear","rebuttal"})
        self.assertTrue(all(len(v["sha256"])==64 for v in out["reports"].values()))
        self.assertNotIn("quarantined secret beta", json.dumps(out))
        m={x["claim_id"]:x for x in out["claim_mapping"]}
        self.assertEqual(m["C2"]["audit_status"],"quarantined")
        self.assertIn("bear",m["C2"]["source_reports"])
class F55Identity(unittest.TestCase):
    def test_normalize_variants(self):
        k=normalize_research_key("022459:目标")
        for v in [" 022459 : 目标 ","22459:目标","022459/目标","022459|目标","０２２４５９：目标".replace("：",":")]:
            self.assertEqual(normalize_research_key(v),k,v)
        self.assertEqual(normalize_fund_code("22459"),"022459")
    def test_variant_shares_budget(self):
        with tempfile.TemporaryDirectory() as d:
            a=Ledger(CFG,"R1",store_path=d+"/l.json",research_key="022459:目标")
            a.charge("bull",model="m",input_tokens=100000,output_tokens=0,finish_reason="stop",peak=False)
            b=Ledger(CFG,"R2",store_path=d+"/l.json",research_key=" 22459 / 目标 ")
            self.assertAlmostEqual(b.total_spent,0.1)
    def test_alias(self):
        self.assertEqual(normalize_research_key("a500联接",aliases={"a500联接":"022459:目标"}),
                         "022459:目标")
class F56Docs(unittest.TestCase):
    def test_no_stale_stage1(self):
        base=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..")
        for f in ["README.md","SKILL.md","tests/README.md"]:
            t=open(os.path.join(base,f),encoding="utf-8").read()
            self.assertNotIn("编排逻辑未实现",t,f)
            self.assertNotIn("本阶段占位",t,f)
        self.assertIn("fix5",open(os.path.join(base,"README.md"),encoding="utf-8").read())
class CrossImpact(unittest.TestCase):
    def test_peak_plus_freeze_plus_identity(self):
        with tempfile.TemporaryDirectory() as d:
            led=Ledger(CFG,"R",store_path=d+"/l.json",research_key="22459:目标",
                       now_fn=lambda: at(2027,1,4,10,0))
            rid=led.reserve("bull",1000,1000)  # auto peak
            led.settle(rid,"bull",model="m",input_tokens=50000,output_tokens=0,
                       finish_reason="stop")  # auto peak, over reservation
            b=Ledger(CFG,"R2",store_path=d+"/l.json",research_key="022459:目标",
                     now_fn=lambda: at(2027,1,4,20,0))
            with self.assertRaises(BudgetExceeded): b.reserve("bear",100,100)
if __name__=="__main__":
    unittest.main(verbosity=2)
