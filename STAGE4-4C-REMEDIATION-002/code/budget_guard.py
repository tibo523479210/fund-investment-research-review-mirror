"""STAGE4-4C-REMEDIATION-002 budget-guard primitives (independent file,
not merged into Stage3 skill).

F1-1 token upper bound, F1-2 Ed25519 signed unfreeze authorization,
F1-3 external signed audit sink. Stdlib only; no real API calls.
"""
import hashlib, hmac, json, os

# ---------------- F1-1: conservative input-token upper bound ----------------
class TokenBoundError(ValueError):
    pass

def input_token_upper_bound(full_text, template_overhead_tokens):
    """Conservative upper bound on prompt tokens for the EXACT text sent.

    No reliable DeepSeek tokenizer is available offline in this
    environment (no tiktoken/transformers, provider tokenizer not
    vendored), so character count must NOT be passed off as token count.
    Bound used instead: DeepSeek-family tokenizers are byte-level BPE;
    every content token encodes at least one UTF-8 byte of the input,
    therefore content_tokens <= len(text.encode('utf-8')). Chat-template /
    special tokens are not part of the text, so an explicit, caller-
    supplied template_overhead_tokens allowance is added. If the
    overhead is unknown the caller must refuse to send (fail closed) --
    this function refuses a missing/negative overhead rather than
    guessing. Lone surrogates / non-str input cannot be encoded and are
    refused. The bound is deliberately loose (ASCII ~4x, CJK ~3x typical
    token counts); looseness only makes reservations larger, never
    smaller. It does NOT bound provider-side hidden system-prompt
    injection beyond the declared overhead; see REPORT F1-4.
    """
    if not isinstance(full_text, str):
        raise TokenBoundError("full_text must be str; refusing to estimate")
    if (not isinstance(template_overhead_tokens, int)
            or isinstance(template_overhead_tokens, bool)
            or template_overhead_tokens < 0):
        raise TokenBoundError(
            "template_overhead_tokens unknown; refusing to send "
            "(cannot bound template/special tokens)")
    try:
        nbytes = len(full_text.encode("utf-8"))
    except UnicodeEncodeError as e:
        raise TokenBoundError(f"text not UTF-8 encodable ({e}); refusing")
    return nbytes + template_overhead_tokens

# ---------------- F1-2: Ed25519 (RFC 8032, verify + sign for external signer)
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
def _H(m): return hashlib.sha512(m).digest()
def _expmod(b, e, m):
    return pow(b, e, m)
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)
def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x
_By = (4 * pow(5, _Q - 2, _Q)) % _Q
_Bx = _xrecover(_By)
_B = (_Bx % _Q, _By % _Q)
def _edwards(P, Qp):
    x1, y1 = P; x2, y2 = Qp
    denom = pow(1 + _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    x3 = (x1 * y2 + x2 * y1) * denom % _Q
    denom2 = pow(1 - _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    y3 = (y1 * y2 + x1 * x2) * denom2 % _Q
    return x3, y3
def _scalarmult(P, e):
    if e == 0:
        return (0, 1)
    Qp = _scalarmult(P, e // 2)
    Qp = _edwards(Qp, Qp)
    if e & 1:
        Qp = _edwards(Qp, P)
    return Qp
def _encodeint(y):
    return y.to_bytes(32, "little")
def _encodepoint(P):
    x, y = P
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8)) for i in range(32))
def _bit(h, i):
    return (h[i // 8] >> (i % 8)) & 1
def _publickey(sk32):
    h = _H(sk32)
    a = 2**254 + sum(2**i * _bit(h, i) for i in range(3, 254))
    return _encodepoint(_scalarmult(_B, a))
def ed25519_sign(sk32, msg):
    """For the EXTERNAL authorizer/reviewer signer (and local tests).
    Private keys never enter the ledger/executor process in production."""
    if len(sk32) != 32:
        raise ValueError("secret key seed must be 32 bytes")
    h = _H(sk32)
    a = 2**254 + sum(2**i * _bit(h, i) for i in range(3, 254))
    pk = _publickey(sk32)
    r = int.from_bytes(_H(h[32:64] + msg), "little") % _L
    R = _scalarmult(_B, r)
    S = (r + int.from_bytes(_H(_encodepoint(R) + pk + msg), "little") * a) % _L
    return _encodepoint(R) + _encodeint(S)
def ed25519_public_key(sk32):
    if len(sk32) != 32:
        raise ValueError("secret key seed must be 32 bytes")
    return _publickey(sk32)
def _decodeint(s):
    return int.from_bytes(s, "little")
def _decodepoint(s):
    y = sum(2**i * _bit(s, i) for i in range(255))
    x = _xrecover(y)
    if x & 1 != _bit(s, 255):
        x = _Q - x
    return (x, y)
def ed25519_verify(pk32, msg, sig64):
    try:
        if len(pk32) != 32 or len(sig64) != 64:
            return False
        R = _decodepoint(sig64[:32])
        A = _decodepoint(pk32)
        S = _decodeint(sig64[32:64])
        if S >= _L:
            return False
        h = int.from_bytes(_H(sig64[:32] + pk32 + msg), "little") % _L
        return _scalarmult(_B, S) == _edwards(R, _scalarmult(A, h))
    except Exception:
        return False

AUTH_FIELDS = ("authorization_id", "authorizer_id", "reviewer_id",
               "executor_id", "scope", "research_key", "freeze_id",
               "reason", "issued_at", "expires_at", "nonce")
def canonical_auth_bytes(auth):
    """Exact bytes both authorizer and reviewer must sign. Any field
    change after signing invalidates both signatures."""
    body = {k: auth.get(k) for k in AUTH_FIELDS}
    return json.dumps(body, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")

# ---------------- F1-3: external signed audit sink ----------------
class AuditSinkError(Exception):
    pass

class FileAuditSink:
    """Append-only audit log in a SEPARATE location, each entry chained
    AND HMAC-signed with a key held by the audit side (key file 0600,
    not stored in the ledger). The ledger stores only the latest
    receipt anchor {seq, entry_hash}; rewriting the local ledger chain
    cannot reproduce the external anchor, and rewriting the external
    log without the audit key fails signature verification.
    Limit (stated, not hidden): an attacker controlling BOTH files AND
    the audit key can forge history. Production deployment requires a
    genuinely independent append-only/WORM or remote audit service;
    this file sink proves the interface and detection logic locally."""
    def __init__(self, path, key):
        if not isinstance(key, (bytes, bytearray)) or len(key) < 32:
            raise AuditSinkError("audit key must be >=32 bytes")
        self.path, self.key = path, bytes(key)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    @classmethod
    def from_key_file(cls, path, key_path):
        os.makedirs(os.path.dirname(os.path.abspath(key_path)), exist_ok=True)
        if os.path.isfile(key_path):
            key = bytes.fromhex(open(key_path).read().strip())
        else:
            key = os.urandom(32)
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(key.hex())
        return cls(path, key)
    def _sign(self, body):
        return hmac.new(self.key, json.dumps(
            body, ensure_ascii=False, sort_keys=True).encode(),
            hashlib.sha256).hexdigest()
    def entries(self):
        if not os.path.isfile(self.path):
            return []
        out = []
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out
    def append(self, event):
        ents = self.entries()
        prev = ents[-1]["entry_hash"] if ents else "GENESIS"
        body = {"seq": len(ents) + 1, "prev_hash": prev, **event}
        body["entry_hash"] = hashlib.sha256(json.dumps(
            body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        body["signature"] = self._sign(
            {k: body[k] for k in ("seq", "prev_hash", "entry_hash")})
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(body, ensure_ascii=False) + "\n")
            f.flush(); os.fsync(f.fileno())
        return {"seq": body["seq"], "entry_hash": body["entry_hash"],
                "signature": body["signature"]}
    def verify(self):
        prev = "GENESIS"
        for i, e in enumerate(self.entries(), 1):
            if e.get("seq") != i or e.get("prev_hash") != prev:
                return False
            body = {k: v for k, v in e.items()
                    if k not in ("entry_hash", "signature")}
            if hashlib.sha256(json.dumps(
                    body, ensure_ascii=False, sort_keys=True).encode()
                    ).hexdigest() != e.get("entry_hash"):
                return False
            expect = self._sign({k: e[k] for k in
                                 ("seq", "prev_hash", "entry_hash")})
            if not hmac.compare_digest(expect, e.get("signature", "")):
                return False
            prev = e["entry_hash"]
        return True
    def anchor(self):
        ents = self.entries()
        if not ents:
            return None
        last = ents[-1]
        return {"seq": last["seq"], "entry_hash": last["entry_hash"]}
