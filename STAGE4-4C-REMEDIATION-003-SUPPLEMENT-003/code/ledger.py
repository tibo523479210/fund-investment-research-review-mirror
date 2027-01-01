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
import contextlib, copy, datetime, fcntl, hashlib, json, math, os, uuid
from decimal import Decimal, ROUND_HALF_UP
from common import normalize_research_key, parse_date_strict, is_peak_time
from budget_guard import canonical_auth_bytes, ed25519_verify, AUTH_FIELDS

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
    def __init__(self, config, run_id, store_path=None, research_key=None, now_fn=None,
                 trusted_identities=None, executor_id=None, audit_sink=None,
                 allow_test_audit_sink=False):
        # 002 F1-2/F1-3: trusted identity registry {id:{role,public_key_hex}}
        # and external audit sink are injected from protected config, never
        # accepted from the authorization dict / caller at unfreeze time.
        self.trusted_identities = trusted_identities or {}
        self.executor_id = executor_id
        self.audit_sink = audit_sink
        self.allow_test_audit_sink = allow_test_audit_sink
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
    def reserve_with_gate(self, role, est_input_tokens, est_output_tokens,
                          gate_fn, peak=None):
        """SUPPLEMENT-002: hard-cap check + reservation ATOMIC under the
        cross-process lock. gate_fn(remaining_micro_global) runs inside
        the lock on the latest record; if it raises, no reservation is
        persisted and caller must not send. Closes check-then-reserve
        race between concurrent callers."""
        if role not in self.role_limits: raise BudgetExceeded(f"unknown role {role}")
        peak, peak_source = self.peak_now(peak)
        est_micro = self.cost_micro(est_input_tokens, est_output_tokens, peak)
        est = _from_micro(est_micro); rid = uuid.uuid4().hex[:12]
        def fn(rec):
            if rec.get("budget_frozen"):
                raise BudgetExceeded("budget frozen; model NOT called")
            gate_fn(self._remaining_micro(rec))  # raises => refuse, zero send
            if est_micro > self._remaining_micro(rec, role):
                raise BudgetExceeded(
                    f"pre-call reservation refused for {role}: estimated {est:.4f} "
                    f"> remaining {self._remaining(rec, role):.4f}; model NOT called")
            rec.setdefault("reservations", {})[rid] = {
                "role": role, "amount": est, "amount_micro": est_micro,
                "run_id": self.run_id, "pid": os.getpid(), "status": "active",
                "created_at": _now().isoformat(),
                "est_input_tokens": est_input_tokens,
                "est_output_tokens": est_output_tokens,
                "peak": peak, "peak_source": peak_source}
            return rid
        return self._atomic(fn)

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
                "freeze_id": "FRZ-" + uuid.uuid4().hex[:12],
                "reason": "actual cost exceeded pre-call reservation",
                "role": role, "over_micro": c_micro - r_micro,
                "at": _now().isoformat(),
                "note": "hard stop: subsequent reservations refused until authorized unfreeze (see unfreeze_budget)"}
            self._append_freeze_audit(rec, {"event": "frozen", **rec["budget_frozen"]})
        if rec["total_spent_micro"] > _to_micro(self.total_limit) or \
                rec["role_spent_micro"][role] > _to_micro(self.role_limits[role]):
            if not rec.get("budget_frozen"):
                rec["budget_frozen"] = {
                    "freeze_id": "FRZ-" + uuid.uuid4().hex[:12],
                    "reason": "settlement exceeded role/global limit", "role": role,
                    "at": _now().isoformat(),
                    "note": "hard stop: subsequent reservations refused until authorized unfreeze"}
                self._append_freeze_audit(rec, {"event": "frozen", **rec["budget_frozen"]})
        if rec["total_spent_micro"] > _to_micro(self.total_limit):
            raise BudgetExceeded(f"global budget exceeded: {rec['total_spent_cny']:.4f} > {self.total_limit} CNY (research_key={self.research_key}); hard stop, actual cost recorded")
        if rec["role_spent_micro"][role] > _to_micro(self.role_limits[role]):
            raise BudgetExceeded(f"role {role} budget exceeded: {rec['role_spent_cny'][role]:.4f} > {self.role_limits[role]} CNY; no borrowing; hard stop, actual cost recorded")
        return entry


    # ---- authorized unfreeze (4c remediation F1) ----
    def _append_freeze_audit(self, rec, event):
        """Local hash chain (edit detection only, NOT proof against a
        full rewrite) PLUS external signed audit sink anchor (002 F1-3).
        The ledger stores only the sink receipt anchor; rewriting the
        whole local chain cannot reproduce it."""
        if not isinstance(event, dict) or any(
                not isinstance(k, str) or k.startswith("_") or k in
                ("seq", "prev_hash", "entry_hash", "signature",
                 "research_key", "local_entry_hash") for k in event):
            raise BudgetExceeded("freeze audit event reserved fields; refusing")
        hist = rec.setdefault("freeze_history", [])
        prev = hist[-1]["entry_hash"] if hist else "GENESIS"
        body = {**event, "seq": len(hist) + 1, "prev_hash": prev}
        body["entry_hash"] = hashlib.sha256(
            json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        hist.append(body)
        if self.audit_sink is not None:
            receipt = self.audit_sink.append(
                {**event, "research_key": self.research_key,
                 "local_entry_hash": body["entry_hash"]})
            rec["audit_anchor"] = {"seq": receipt["seq"],
                                   "entry_hash": receipt["entry_hash"]}
        else:
            rec["audit_anchor"] = None
        return body

    def _verify_signed_authorization(self, authorization):
        """002 F1-2: authorization dict alone is NEVER trusted. Both
        authorizer and reviewer must Ed25519-sign canonical_auth_bytes
        with keys from the injected trusted registry; executor must be a
        third, distinct registered identity and match this ledger's
        executor. Forgery/impersonation without private keys fails."""
        if not isinstance(authorization, dict):
            raise BudgetExceeded("unfreeze refused: authorization not a dict")
        missing=[k for k in AUTH_FIELDS if not authorization.get(k)]
        if missing:
            raise BudgetExceeded(f"unfreeze refused: missing fields {missing}")
        if authorization["scope"] != "budget_unfreeze":
            raise BudgetExceeded("unfreeze refused: scope must be budget_unfreeze")
        ids={k:authorization[k] for k in ("authorizer_id","reviewer_id","executor_id")}
        if len(set(ids.values())) != 3:
            raise BudgetExceeded("unfreeze refused: authorizer/reviewer/executor must be three distinct identities")
        if not self.executor_id or authorization["executor_id"] != self.executor_id:
            raise BudgetExceeded("unfreeze refused: executor_id does not match this ledger executor")
        for field, role in (("authorizer_id","authorizer"),("reviewer_id","reviewer"),("executor_id","executor")):
            ident=self.trusted_identities.get(ids[field])
            if not ident or ident.get("role") != role:
                raise BudgetExceeded(f"unfreeze refused: {field}={ids[field]!r} not a registered {role}")
        if normalize_research_key(authorization["research_key"]) != self.research_key:
            raise BudgetExceeded("unfreeze refused: research_key mismatch")
        try:
            issued=datetime.datetime.fromisoformat(authorization["issued_at"])
            expires=datetime.datetime.fromisoformat(authorization["expires_at"])
        except Exception:
            raise BudgetExceeded("unfreeze refused: issued_at/expires_at not ISO timestamps")
        if issued.tzinfo is None or expires.tzinfo is None:
            raise BudgetExceeded("unfreeze refused: timestamps must carry timezone")
        now=self._now_fn()
        if expires <= issued or (expires-issued).total_seconds() > 7*86400:
            raise BudgetExceeded("unfreeze refused: invalid/excessive validity window")
        if now < issued or now > expires:
            raise BudgetExceeded("unfreeze refused: authorization expired or not yet valid")
        msg=canonical_auth_bytes(authorization)
        for field, sig_field in (("authorizer_id","authorizer_signature"),("reviewer_id","reviewer_signature")):
            pk_hex=self.trusted_identities[ids[field]].get("public_key_hex") or ""
            sig_hex=authorization.get(sig_field) or ""
            try:
                ok=ed25519_verify(bytes.fromhex(pk_hex), msg, bytes.fromhex(sig_hex))
            except Exception:
                ok=False
            if not ok:
                raise BudgetExceeded(f"unfreeze refused: {sig_field} signature verification failed (forged/unsigned authorization)")
    def verify_external_audit(self):
        """002 F1-3 cross-check: external sink chain+signatures valid,
        sink anchor equals ledger-stored anchor, and external
        freeze/unfreeze events match local history event-for-event.
        Local-only hash chain is edit detection, not anti-forgery."""
        if self.audit_sink is None:
            return False
        rec=self._fresh()
        if not self.verify_freeze_history():
            return False
        try:
            if not self.audit_sink.verify():
                return False
            if self.audit_sink.anchor() != rec.get("audit_anchor"):
                return False
        except Exception:
            return False
        ext=[(e.get("event"),e.get("freeze_id"),e.get("local_entry_hash"))
             for e in self.audit_sink.entries()
             if e.get("research_key")==self.research_key]
        loc=[(e.get("event"),e.get("freeze_id"),e.get("entry_hash"))
             for e in rec.get("freeze_history",[])]
        return ext==loc
    def unfreeze_budget(self, authorization):
        """ONLY way to clear a freeze; requires dual Ed25519 signatures
        from registered authorizer+reviewer, distinct executor, scope/
        research_key/freeze_id binding, validity window, anti-replay
        (authorization_id+nonce consumed once, checked against ledger
        AND external audit), and a verifiable external audit anchor.
        Never resets spent/entries/research_key."""
        self._verify_signed_authorization(authorization)
        if self.audit_sink is None:
            raise BudgetExceeded("unfreeze refused: no external audit sink configured (fail closed)")
        if not getattr(self.audit_sink, "production_grade", False) \
                and not self.allow_test_audit_sink:
            raise BudgetExceeded("unfreeze refused: audit sink is not "
                "production-grade independent remote/WORM (003 F2)")
        if not self.verify_external_audit():
            raise BudgetExceeded("unfreeze refused: external audit anchor verification failed (possible tampering)")
        try:
            ext_used={e.get("authorization_id") for e in self.audit_sink.entries()}
        except Exception:
            raise BudgetExceeded("unfreeze refused: audit service unavailable (fail closed)")
        if authorization["authorization_id"] in ext_used:
            raise BudgetExceeded("unfreeze refused: authorization_id already used (replay)")
        def fn(rec):
            frz=rec.get("budget_frozen")
            if not frz: raise BudgetExceeded("unfreeze refused: budget is not frozen")
            if frz.get("freeze_id") != authorization["freeze_id"]:
                raise BudgetExceeded("unfreeze refused: freeze_id mismatch (stale authorization)")
            used=rec.setdefault("used_authorization_ids",[])
            nonces=rec.setdefault("used_authorization_nonces",[])
            if authorization["authorization_id"] in used or authorization["nonce"] in nonces:
                raise BudgetExceeded("unfreeze refused: authorization replay")
            spent_before=rec["total_spent_micro"]
            audit=self._append_freeze_audit(rec,{
                "event":"unfrozen","freeze_id":frz["freeze_id"],
                "authorization_id":authorization["authorization_id"],
                "authorizer_id":authorization["authorizer_id"],
                "reviewer_id":authorization["reviewer_id"],
                "executor_id":authorization["executor_id"],
                "nonce":authorization["nonce"],
                "reason":authorization["reason"],
                "issued_at":authorization["issued_at"],
                "expires_at":authorization["expires_at"],
                "at":_now().isoformat(),
                "total_spent_micro_at_unfreeze":spent_before,
                "note":"dual-signed authorization; cumulative spent/entries/research_key NOT reset"})
            used.append(authorization["authorization_id"]); nonces.append(authorization["nonce"])
            del rec["budget_frozen"]
            assert rec["total_spent_micro"]==spent_before
            return audit
        return self._atomic(fn)

    def verify_freeze_history(self):
        """Recompute hash chain; any edited/deleted audit entry fails."""
        hist = self._fresh().get("freeze_history", []); prev = "GENESIS"
        for i, e in enumerate(hist, 1):
            if e.get("seq") != i or e.get("prev_hash") != prev: return False
            body = {k: v for k, v in e.items() if k != "entry_hash"}
            if hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest() != e["entry_hash"]:
                return False
            prev = e["entry_hash"]
        return True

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
                "budget_frozen": rec.get("budget_frozen"),
                "freeze_history": rec.get("freeze_history", [])}
