"""4c remediation F1/F2: per-actual-request budget reservation Caller.

Root cause fixed: previously ONE reservation (sized for one request:
est_input=len(prompt+package), est_output=max_out) covered a Caller that
could internally issue a SECOND actual HTTP request (schema rerun) and
aggregate both usages into that single settlement; the FORMAT suffix the
Caller appends was also absent from the input estimate. Actual cost could
therefore exceed the reservation and freeze the ledger.

Rules now:
- Every actual HTTP request reserves BEFORE sending, sized on the EXACT
  full text sent (incl. format suffix) + max_output_tokens, and settles
  separately with its own usage. Schema rerun = new reservation.
- If reservation is refused (budget/frozen), the request is NOT sent.
- max_output_tokens received from orchestrator is forwarded as the
  provider field max_tokens (parameter-driven, never hardcoded);
  build_payload() is pure/local so tests can verify the exact HTTP body
  without any real API call. Provider-side enforcement remains a
  provider claim; see REPORT (finish_reason=length at exactly 2500 in 4c
  records is observational evidence, not a guarantee)."""
import json

def build_payload(model, full_text, max_output_tokens):
    if not isinstance(max_output_tokens, int) or max_output_tokens <= 0:
        raise ValueError("max_output_tokens must be positive int")
    return {"model": model, "messages": [{"role": "user", "content": full_text}],
            "max_tokens": max_output_tokens, "stream": False}

class PerRequestCaller:
    """transport(payload)->provider_json injected (real HTTP or stub)."""
    def __init__(self, ledger, transport, model="deepseek-flash", format_suffix=None):
        self.ledger, self.transport, self.model = ledger, transport, model
        self.format_suffix = format_suffix or {}
        self.actual_requests = 0; self.records = []
    def _once(self, role, full_text, max_output_tokens):
        # reserve on EXACT text to be sent, before any request
        rid = self.ledger.reserve(role, max(1, len(full_text)), max_output_tokens)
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
            finish_reason=out["choices"][0].get("finish_reason") or "stop")
        rec = {"role": role, "payload_max_tokens": payload["max_tokens"],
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
            raise ValueError("max_output_tokens required; refusing uncapped call")
        full = prompt + "\n\n【随附材料】\n" + package_text + self.format_suffix.get(role, "")
        out, _ = self._once(role, full, max_output_tokens)
        text = out["choices"][0]["message"].get("content", "")
        structured = self._parse(text) if role in ("audit", "risk", "chair") else None
        finish = out["choices"][0].get("finish_reason") or "stop"
        if role in ("audit", "risk", "chair") and structured is None and finish != "length":
            # schema rerun: SEPARATE reservation+settlement (never aggregated)
            out2, _ = self._once(role, full + "\n\n上次输出不是合法JSON。只输出JSON对象。",
                                 max_output_tokens)
            text = out2["choices"][0]["message"].get("content", "")
            structured = self._parse(text)
            finish = out2["choices"][0].get("finish_reason") or "stop"
        # usage fields report LAST request only; ledger holds per-request entries
        last = self.records[-1]["usage"]
        return {"text": text, "structured": structured,
                "input_tokens": last.get("prompt_tokens", 0),
                "output_tokens": last.get("completion_tokens", 0),
                "finish_reason": finish, "model": self.model,
                "actual_requests": self.actual_requests}
