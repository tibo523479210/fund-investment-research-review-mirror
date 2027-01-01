"""003 per-actual-request Caller.

F3: template overhead / input bound ONLY from TrustedBudgetConfig
(hash-pinned protected file in production). Caller-supplied overhead
parameter removed; passing one raises. Reserved text SHA256 must equal
payload content SHA256 (verified before transport).
F4: send requires signed provider hard-cap attestation verified
against trusted verifier registry, bound to research_key+model and
cap<=remaining. Unsigned/forged/tampered/expired/out-of-scope dicts
refused before reserve, zero send. No real provider evidence exists
in this environment => production sends refused (fail closed).
Reservation peak-priced; each actual request reserved/settled alone.
"""
import datetime, hashlib, json
from budget_guard import (input_token_upper_bound, TokenBoundError,
                          verify_hard_cap_attestation, HardCapRefused)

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
                 hard_cap_evidence_bytes=None, now_fn=None, **kw):
        if kw:
            raise TypeError(
                f"caller-supplied budget parameters forbidden {sorted(kw)}; "
                "use TrustedBudgetConfig / signed attestation")
        self.ledger, self.transport, self.model = ledger, transport, model
        self.trusted_config = trusted_config
        self.format_suffix = format_suffix or {}
        self.hard_cap_attestation = hard_cap_attestation
        self.trusted_verifiers = trusted_verifiers or {}
        self.hard_cap_evidence_bytes = hard_cap_evidence_bytes
        self._now_fn = now_fn or (lambda: datetime.datetime.now(
            datetime.timezone.utc))
        self.actual_requests = 0; self.records = []
    def _check_hard_cap(self):
        remaining_micro = int(round(self.ledger.remaining() * 1_000_000))
        return verify_hard_cap_attestation(
            self.hard_cap_attestation, self.trusted_verifiers,
            research_key=self.ledger.research_key, model=self.model,
            remaining_micro=remaining_micro, now=self._now_fn(),
            evidence_bytes=self.hard_cap_evidence_bytes)
    def _once(self, role, full_text, max_output_tokens):
        cfg = self.trusted_config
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
        self._check_hard_cap()
        text_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        rid = self.ledger.reserve(role, est_input, max_output_tokens, peak=True)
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
        entry = self.ledger.settle(
            rid, role, model=out.get("model", self.model),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            finish_reason=out["choices"][0].get("finish_reason") or "stop",
            peak=True)
        rec = {"role": role, "payload_max_tokens": payload["max_tokens"],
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
