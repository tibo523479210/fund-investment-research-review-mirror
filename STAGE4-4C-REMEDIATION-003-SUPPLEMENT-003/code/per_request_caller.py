"""003 per-actual-request Caller.

F3: template overhead / input bound ONLY from TrustedBudgetConfig
(hash-pinned protected file in production). Caller-supplied overhead
parameter removed; passing one raises. Reserved text SHA256 must equal
payload content SHA256 (verified before transport).
F4 (SUPPLEMENT-002): production send requires evidence MATERIAL +
trusted-verifier attestation + trusted expected provider/account/
subkey + revocation registry + provider PER-REQUEST cap
<=min(remaining,CNY1), checked ATOMICALLY with reservation under
ledger lock. Cumulative caps / max_tokens / local reservation do
NOT guarantee single request <=CNY1; post-hoc freeze != pre-hoc
prevention. No real provider evidence here => production refused.
Synthetic evidence only with explicit production_mode=False (stub).
SUPPLEMENT-003 F2: production_mode=True REQUIRES a TrustedBudgetConfig
minted by from_protected_file (trusted is True + provenance re-verified
against pinned SHA256 at construction AND before every send; file
replacement after load is detected). Direct/test config, wrong type,
missing config, or non-bool production_mode => refuse, zero send.
production_mode/trusted_config are read-only; for_production() is the
production entry point (config path + pinned hash, no mode switch).
Test mode (production_mode=False) is explicitly isolated: it can never
be flipped to production on a live object.
Reservation peak-priced; each actual request reserved/settled alone.
"""
import datetime, hashlib, json
from budget_guard import (input_token_upper_bound, TokenBoundError,
                          verify_hard_cap_attestation, HardCapRefused,
                          TrustedBudgetConfig, TrustedConfigError)

def build_payload(model, full_text, max_output_tokens):
    if not isinstance(max_output_tokens, int) or max_output_tokens <= 0:
        raise ValueError("max_output_tokens must be positive int")
    return {"model": model,
            "messages": [{"role": "user", "content": full_text}],
            "max_tokens": max_output_tokens, "stream": False}

class PerRequestCaller:
    def __init__(self, ledger, transport, trusted_config,
                 model="deepseek-flash", format_suffix=None,
                 hard_cap_attestation=None, trusted_verifiers=None,
                 hard_cap_evidence_bytes=None, now_fn=None,
                 production_mode=True, expected_provider=None,
                 expected_account_id_hash=None,
                 expected_subkey_id_hash=None,
                 revocation_registry=None, **kw):
        if kw:
            raise TypeError(
                f"caller-supplied budget parameters forbidden {sorted(kw)}; "
                "use TrustedBudgetConfig / signed attestation")
        if production_mode is not True and production_mode is not False:
            raise TrustedConfigError(
                "production_mode must be exactly True or False; refusing")
        self._production_mode = production_mode
        self._production_entry = False
        self._validate_config(trusted_config)  # before any send possible
        self.ledger, self.transport, self.model = ledger, transport, model
        self._trusted_config = trusted_config
        self.format_suffix = format_suffix or {}
        self.hard_cap_attestation = hard_cap_attestation
        self.trusted_verifiers = trusted_verifiers or {}
        self.hard_cap_evidence_bytes = hard_cap_evidence_bytes
        self.expected_provider = expected_provider
        self.expected_account_id_hash = expected_account_id_hash
        self.expected_subkey_id_hash = expected_subkey_id_hash
        self.revocation_registry = revocation_registry
        self._cap_info = None
        self._now_fn = now_fn or (lambda: datetime.datetime.now(
            datetime.timezone.utc))
        self.actual_requests = 0; self.records = []
    @property
    def production_mode(self): return self._production_mode
    @production_mode.setter
    def production_mode(self, v):
        raise TrustedConfigError("production_mode is immutable; "
                                 "test/production isolation")
    @property
    def trusted_config(self): return self._trusted_config
    @trusted_config.setter
    def trusted_config(self, v):
        raise TrustedConfigError("trusted_config is immutable")
    def _validate_config(self, cfg):
        if type(cfg) is not TrustedBudgetConfig:
            raise TrustedConfigError(
                f"trusted_config must be TrustedBudgetConfig, got "
                f"{type(cfg).__name__}; refusing (zero send)")
        if self._production_mode is True:
            if cfg.trusted is not True:
                raise TrustedConfigError(
                    "production requires trusted config from "
                    "from_protected_file; test/direct config refused "
                    "(zero send)")
            cfg.verify_provenance()  # pinned hash + file + values
        return cfg
    @classmethod
    def for_production(cls, ledger, transport, config_path,
                       pinned_config_sha256, **kw):
        """Production entry: config ONLY from protected file + pinned
        SHA256; production_mode forced True, cannot be switched off."""
        if "production_mode" in kw or "trusted_config" in kw:
            raise TrustedConfigError(
                "for_production forbids production_mode/trusted_config "
                "override; refusing")
        cfg = TrustedBudgetConfig.from_protected_file(
            config_path, pinned_config_sha256)
        obj = cls(ledger, transport, cfg, production_mode=True, **kw)
        obj._production_entry = True
        return obj
    def _check_hard_cap(self, remaining_micro):
        self._cap_info = verify_hard_cap_attestation(
            self.hard_cap_attestation, self.trusted_verifiers,
            research_key=self.ledger.research_key, model=self.model,
            remaining_micro=remaining_micro, now=self._now_fn(),
            evidence_bytes=self.hard_cap_evidence_bytes,
            production=self.production_mode,
            expected_provider=self.expected_provider,
            expected_account_id_hash=self.expected_account_id_hash,
            expected_subkey_id_hash=self.expected_subkey_id_hash,
            revocation_registry=self.revocation_registry)
        return self._cap_info
    def _once(self, role, full_text, max_output_tokens):
        if self._production_entry and self._production_mode is not True:
            raise TrustedConfigError("production entry mode tampered; refusing")
        cfg = self._validate_config(self._trusted_config)  # per-send recheck
        overhead = cfg.template_overhead_tokens
        if cfg.provider_hidden_prompt_allowance_tokens < 0:
            # Hidden prompt unknown: bound incomplete; only a verified
            # provider hard cap (checked next) can cover residual.
            pass
        else:
            overhead += cfg.provider_hidden_prompt_allowance_tokens
        est_input = input_token_upper_bound(full_text, overhead)
        if est_input > cfg.max_input_token_bound:
            raise TokenBoundError(
                f"input token upper bound {est_input} > trusted cap "
                f"{cfg.max_input_token_bound}; refusing")
        text_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        # hard-cap verification + reservation atomic under ledger lock
        rid = self.ledger.reserve_with_gate(
            role, est_input, max_output_tokens, self._check_hard_cap, peak=True)
        payload = build_payload(self.model, full_text, max_output_tokens)
        payload_hash = hashlib.sha256(
            payload["messages"][0]["content"].encode("utf-8")).hexdigest()
        if payload_hash != text_hash:
            self.ledger.release_reservation(rid, "payload/reserved text mismatch")
            raise TokenBoundError("payload content != reserved text; refusing")
        self.actual_requests += 1
        try:
            out = self.transport(payload)
        except Exception as e:
            self.ledger.hold_reservation(
                rid, f"transport exception, usage unknown: {e}")
            raise
        usage = out.get("usage", {})
        try:
            entry = self.ledger.settle(
                rid, role, model=out.get("model", self.model),
                input_tokens=usage.get("prompt_tokens", 0),
                output_tokens=usage.get("completion_tokens", 0),
                finish_reason=out["choices"][0].get("finish_reason") or "stop",
                peak=True)
        except Exception:
            # settlement recorded + freeze may raise (over-limit): still
            # record layer distinction from persisted ledger entry
            ents = self.ledger.entries
            entry = ents[-1] if ents else {"cost_cny": None,
                                           "over_reservation_cny": None,
                                           "reserved_cny": None}
            self.records.append({"role": role, "usage": usage,
                "budget_layers": {
                    "local_reservation_cny": entry.get("reserved_cny"),
                    "provider_per_request_cap_micro":
                        (self._cap_info or {}).get("per_request_cap_micro"),
                    "provider_cumulative_cap": None,
                    "actual_settlement_cny": entry.get("cost_cny"),
                    "production_mode": self.production_mode},
                "cost_cny": entry.get("cost_cny")})
            raise
        rec = {"role": role, "payload_max_tokens": payload["max_tokens"],
               "budget_layers": {
                   "local_reservation_cny": entry.get("reserved_cny"),
                   "provider_per_request_cap_micro":
                       (self._cap_info or {}).get("per_request_cap_micro"),
                   "provider_cumulative_cap": None,
                   "actual_settlement_cny": entry["cost_cny"],
                   "production_mode": self.production_mode},
               "est_input_token_bound": est_input,
               "reserved_text_sha256": text_hash,
               "payload_text_sha256": payload_hash,
               "usage": usage, "cost_cny": entry["cost_cny"],
               "over_reservation_cny": entry["over_reservation_cny"]}
        self.records.append(rec); return out, rec
    @staticmethod
    def _parse(text):
        s, e = text.find("{"), text.rfind("}")
        if s < 0 or e <= s: return None
        try: return json.loads(text[s:e+1])
        except Exception: return None
    def __call__(self, role, prompt, package_text, max_output_tokens=None):
        if max_output_tokens is None:
            raise ValueError("max_output_tokens required; refusing uncapped")
        full = prompt + "\n\n【随附材料】\n" + package_text + \
            self.format_suffix.get(role, "")
        out, _ = self._once(role, full, max_output_tokens)
        text = out["choices"][0]["message"].get("content", "")
        structured = self._parse(text) if role in ("audit", "risk", "chair") else None
        finish = out["choices"][0].get("finish_reason") or "stop"
        if role in ("audit", "risk", "chair") and structured is None \
                and finish != "length":
            out2, _ = self._once(
                role, full + "\n\n上次输出不是合法JSON。只输出JSON对象。",
                max_output_tokens)
            text = out2["choices"][0]["message"].get("content", "")
            structured = self._parse(text)
            finish = out2["choices"][0].get("finish_reason") or "stop"
        last = self.records[-1]["usage"]
        return {"text": text, "structured": structured,
                "input_tokens": last.get("prompt_tokens", 0),
                "output_tokens": last.get("completion_tokens", 0),
                "finish_reason": finish, "model": self.model,
                "actual_requests": self.actual_requests}
