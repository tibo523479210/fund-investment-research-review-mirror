"""002: per-actual-request Caller with token upper bound + hard-cap gate.

F1-1: reserve sized by input_token_upper_bound(exact full text incl.
format suffix + schema-rerun prompt) -- UTF-8 byte bound + declared
template overhead, never len(text) characters passed off as tokens.
Unknown overhead / unencodable text / bound above configured input cap
=> refuse before reserve, zero send.
F1-4: reservation uses PEAK pricing always (worst case). Even so, if
the provider ignores max_tokens, one request's actual cost can exceed
its reservation and, in the worst case, the global CNY 1 limit;
post-hoc freeze does NOT prevent that. Absolute cap therefore cannot
be guaranteed by this architecture alone. Safe refusal: a real send
requires a fresh provider-side hard-cap attestation (prepaid balance /
subkey quota / provider spend limit) whose cap <= current remaining
budget. Without it, refuse to send. Stub transports in tests supply a
synthetic attestation; that does not prove any real provider cap.
"""
import datetime, json
from budget_guard import input_token_upper_bound, TokenBoundError

def build_payload(model, full_text, max_output_tokens):
    if not isinstance(max_output_tokens, int) or max_output_tokens <= 0:
        raise ValueError("max_output_tokens must be positive int")
    return {"model": model, "messages": [{"role": "user", "content": full_text}],
            "max_tokens": max_output_tokens, "stream": False}

class HardCapRefused(Exception):
    pass

class PerRequestCaller:
    def __init__(self, ledger, transport, model="deepseek-flash",
                 format_suffix=None, template_overhead_tokens=None,
                 max_input_token_bound=10000, provider_hard_cap=None,
                 now_fn=None):
        self.ledger, self.transport, self.model = ledger, transport, model
        self.format_suffix = format_suffix or {}
        self.template_overhead_tokens = template_overhead_tokens
        self.max_input_token_bound = max_input_token_bound
        self.provider_hard_cap = provider_hard_cap
        self._now_fn = now_fn or (lambda: datetime.datetime.now(datetime.timezone.utc))
        self.actual_requests = 0; self.records = []
    def _check_hard_cap(self):
        cap = self.provider_hard_cap
        if not isinstance(cap, dict):
            raise HardCapRefused(
                "no provider-side hard-cap attestation; absolute budget "
                "cap cannot be guaranteed if provider ignores max_tokens; "
                "refusing to send (fail closed)")
        if cap.get("type") not in ("prepaid_balance", "subkey_quota",
                                   "provider_spend_limit"):
            raise HardCapRefused(f"unknown hard-cap type {cap.get('type')!r}; refusing")
        cap_micro = cap.get("cap_micro")
        if not isinstance(cap_micro, int) or cap_micro <= 0 or not cap.get("evidence_ref"):
            raise HardCapRefused("hard-cap attestation incomplete; refusing")
        try:
            verified = datetime.datetime.fromisoformat(cap["verified_at"])
        except Exception:
            raise HardCapRefused("hard-cap verified_at invalid; refusing")
        if verified.tzinfo is None:
            raise HardCapRefused("hard-cap verified_at must carry timezone; refusing")
        age_s = (self._now_fn() - verified).total_seconds()
        if age_s < 0 or age_s > 86400:
            raise HardCapRefused("hard-cap attestation stale (>24h); refusing")
        remaining_micro = int(round(self.ledger.remaining() * 1_000_000))
        if cap_micro > remaining_micro:
            raise HardCapRefused(
                f"provider hard cap {cap_micro} micro > remaining budget "
                f"{remaining_micro} micro; refusing to send")
    def _once(self, role, full_text, max_output_tokens):
        # F1-1 bound first (refuses unknown overhead/unencodable), then
        # F1-4 hard-cap gate, then peak-priced reservation; any refusal
        # happens BEFORE transport is touched.
        est_input = input_token_upper_bound(full_text,
                                            self.template_overhead_tokens)
        if est_input > self.max_input_token_bound:
            raise TokenBoundError(
                f"input token upper bound {est_input} > cap "
                f"{self.max_input_token_bound}; refusing to send")
        self._check_hard_cap()
        rid = self.ledger.reserve(role, est_input, max_output_tokens, peak=True)
        payload = build_payload(self.model, full_text, max_output_tokens)
        self.actual_requests += 1
        try:
            out = self.transport(payload)
        except Exception as e:
            self.ledger.hold_reservation(rid, f"transport exception, usage unknown: {e}")
            raise
        usage = out.get("usage", {})
        entry = self.ledger.settle(
            rid, role, model=out.get("model", self.model),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            finish_reason=out["choices"][0].get("finish_reason") or "stop",
            peak=True)
        rec = {"role": role, "payload_max_tokens": payload["max_tokens"],
               "est_input_token_bound": est_input, "usage": usage,
               "cost_cny": entry["cost_cny"],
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
            raise ValueError("max_output_tokens required; refusing uncapped call")
        full = prompt + "\n\n【随附材料】\n" + package_text + self.format_suffix.get(role, "")
        out, _ = self._once(role, full, max_output_tokens)
        text = out["choices"][0]["message"].get("content", "")
        structured = self._parse(text) if role in ("audit", "risk", "chair") else None
        finish = out["choices"][0].get("finish_reason") or "stop"
        if role in ("audit", "risk", "chair") and structured is None and finish != "length":
            out2, _ = self._once(role, full + "\n\n上次输出不是合法JSON。只输出JSON对象。",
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
