"""STAGE4-4C-REMEDIATION-003 production-safety primitives.

Independent remediation directory only; NOT merged into Stage3 skill.
No real model API calls, no real fees.

F1 Ed25519: pure-Python implementation from 002 DELETED from production
path. Signing/verification via libsodium (mature audited C library,
crypto_sign_* = Ed25519) through ctypes. Absent libsodium => refuse
(fail closed), no fallback. Cross-implementation tests use OpenSSL CLI.
F2 External audit: RemoteAuditClient -> separate audit service process
holding the signing key; ledger/executor never sees it. Append-only
WORM interface (no update/delete). Receipts Ed25519-signed; client pins
service public keys incl. rotated predecessors. FileAuditSink is a
TEST DOUBLE ONLY, not production-grade; Ledger refuses unfreeze with
it unless allow_test_audit_sink=True.
F3 Token: template overhead from hash-pinned TrustedBudgetConfig;
callers cannot declare/override. Reserved-text hash == payload hash.
F4 Hard cap: bare dict never trusted; attestation Ed25519-signed by
registered trusted verifier binding provider/account/subkey hashes,
cap, currency, scope (research_key+model), evidence hash, validity.
No real provider evidence exists here => production sends refused;
test-verifier attestations prove mechanism only.
"""
import ctypes, ctypes.util, hashlib, hmac, json, os, urllib.request

class CryptoUnavailable(Exception): pass

def _load_libsodium():
    for name in ("sodium", "libsodium.so.23", "libsodium.so"):
        path = ctypes.util.find_library(name) or name
        try:
            lib = ctypes.CDLL(path)
            if lib.sodium_init() < 0: continue
            return lib
        except OSError: continue
    raise CryptoUnavailable("libsodium unavailable; refusing Ed25519 "
                            "(no pure-Python fallback)")
_SODIUM = _load_libsodium()
_SODIUM.crypto_sign_seed_keypair.argtypes = [ctypes.c_char_p]*3
_SODIUM.crypto_sign_detached.argtypes = [ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_ulonglong), ctypes.c_char_p,
    ctypes.c_ulonglong, ctypes.c_char_p]
_SODIUM.crypto_sign_verify_detached.argtypes = [ctypes.c_char_p,
    ctypes.c_char_p, ctypes.c_ulonglong, ctypes.c_char_p]

def _keypair(seed32):
    if not isinstance(seed32, (bytes, bytearray)) or len(seed32) != 32:
        raise ValueError("seed must be 32 bytes")
    pk, sk = ctypes.create_string_buffer(32), ctypes.create_string_buffer(64)
    if _SODIUM.crypto_sign_seed_keypair(pk, sk, bytes(seed32)) != 0:
        raise CryptoUnavailable("crypto_sign_seed_keypair failed")
    return pk.raw, sk.raw

def ed25519_public_key(seed32): return _keypair(seed32)[0]

def ed25519_sign(seed32, msg):
    """External signer only; private seeds never enter executor in prod."""
    _, sk = _keypair(seed32)
    sig, siglen = ctypes.create_string_buffer(64), ctypes.c_ulonglong(0)
    if _SODIUM.crypto_sign_detached(sig, ctypes.byref(siglen), bytes(msg),
                                     len(msg), sk) != 0:
        raise CryptoUnavailable("crypto_sign_detached failed")
    return sig.raw

def ed25519_verify(pk32, msg, sig64):
    try:
        if len(pk32) != 32 or len(sig64) != 64: return False
        return _SODIUM.crypto_sign_verify_detached(
            bytes(sig64), bytes(msg), len(msg), bytes(pk32)) == 0
    except Exception:
        return False

class TokenBoundError(ValueError): pass

def input_token_upper_bound(full_text, template_overhead_tokens):
    """UTF-8 byte bound + trusted template overhead. Unknown overhead /
    unencodable => refuse. Does not bound provider hidden-prompt
    injection beyond trusted allowance; residual covered only by F4
    hard cap, without which sends are refused."""
    if not isinstance(full_text, str):
        raise TokenBoundError("full_text must be str; refusing")
    if (not isinstance(template_overhead_tokens, int)
            or isinstance(template_overhead_tokens, bool)
            or template_overhead_tokens < 0):
        raise TokenBoundError("template overhead unknown; refusing to send")
    try: nbytes = len(full_text.encode("utf-8"))
    except UnicodeEncodeError as e:
        raise TokenBoundError(f"text not UTF-8 encodable ({e}); refusing")
    return nbytes + template_overhead_tokens

class TrustedConfigError(Exception): pass

class TrustedBudgetConfig:
    """Hash-pinned protected config; immutable; no caller setters.
    Direct construction is test-only (trusted=False)."""
    __slots__ = ("template_overhead_tokens", "max_input_token_bound",
                 "provider_hidden_prompt_allowance_tokens", "trusted", "_frozen")
    def __init__(self, template_overhead_tokens, max_input_token_bound=10000,
                 provider_hidden_prompt_allowance_tokens=None, trusted=False):
        for name, v in (("template_overhead_tokens", template_overhead_tokens),
                        ("max_input_token_bound", max_input_token_bound)):
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise TrustedConfigError(f"{name} must be non-negative int")
        self.template_overhead_tokens = template_overhead_tokens
        self.max_input_token_bound = max_input_token_bound
        # None => unknown hidden prompt => -1 sentinel, fail closed
        self.provider_hidden_prompt_allowance_tokens = \
            -1 if provider_hidden_prompt_allowance_tokens is None \
            else provider_hidden_prompt_allowance_tokens
        self.trusted = trusted; self._frozen = True
    def __setattr__(self, k, v):
        if getattr(self, "_frozen", False):
            raise TrustedConfigError("TrustedBudgetConfig is immutable")
        object.__setattr__(self, k, v)
    @classmethod
    def from_protected_file(cls, path, pinned_sha256):
        raw = open(path, "rb").read()
        if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),
                                   pinned_sha256.lower()):
            raise TrustedConfigError("trusted config hash mismatch; refusing")
        d = json.loads(raw.decode("utf-8"))
        return cls(d["template_overhead_tokens"],
                   d.get("max_input_token_bound", 10000),
                   d.get("provider_hidden_prompt_allowance_tokens"),
                   trusted=True)

AUTH_FIELDS = ("authorization_id", "authorizer_id", "reviewer_id",
               "executor_id", "scope", "research_key", "freeze_id",
               "reason", "issued_at", "expires_at", "nonce")
def canonical_auth_bytes(auth):
    return json.dumps({k: auth.get(k) for k in AUTH_FIELDS},
        ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

CAP_FIELDS = ("attestation_id", "provider", "account_id_hash",
              "subkey_id_hash", "cap_micro", "currency",
              "scope_research_key", "scope_model", "evidence_ref",
              "evidence_sha256", "verifier_id", "issued_at",
              "expires_at", "nonce")
def canonical_cap_bytes(att):
    return json.dumps({k: att.get(k) for k in CAP_FIELDS},
        ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

class HardCapRefused(Exception): pass

def verify_hard_cap_attestation(att, trusted_verifiers, *, research_key,
                                model, remaining_micro, now,
                                evidence_bytes=None):
    """Signed attestation only. trusted_verifiers from protected config.
    Binding: cap<=remaining, scope=research_key+model, CNY, window
    <=24h currently valid, evidence hash match when bytes supplied."""
    import datetime
    if not isinstance(att, dict):
        raise HardCapRefused("no provider hard-cap attestation; refusing")
    missing = [k for k in CAP_FIELDS if att.get(k) in (None, "")]
    if missing:
        raise HardCapRefused(f"hard-cap attestation missing {missing}; refusing")
    if att["currency"] != "CNY":
        raise HardCapRefused("hard-cap currency must be CNY; refusing")
    if not isinstance(att["cap_micro"], int) or isinstance(att["cap_micro"], bool) \
            or att["cap_micro"] <= 0:
        raise HardCapRefused("cap_micro must be positive int; refusing")
    if att["scope_research_key"] != research_key or att["scope_model"] != model:
        raise HardCapRefused("hard-cap scope mismatch; refusing")
    try:
        issued = datetime.datetime.fromisoformat(att["issued_at"])
        expires = datetime.datetime.fromisoformat(att["expires_at"])
    except Exception:
        raise HardCapRefused("hard-cap timestamps invalid; refusing")
    if issued.tzinfo is None or expires.tzinfo is None:
        raise HardCapRefused("hard-cap timestamps need timezone; refusing")
    if expires <= issued or (expires - issued).total_seconds() > 86400:
        raise HardCapRefused("hard-cap window invalid/>24h; refusing")
    if now < issued or now > expires:
        raise HardCapRefused("hard-cap expired/not yet valid; refusing")
    pk_hex = (trusted_verifiers or {}).get(att["verifier_id"])
    if not pk_hex:
        raise HardCapRefused(f"verifier {att['verifier_id']!r} not trusted; refusing")
    try:
        ok = ed25519_verify(bytes.fromhex(pk_hex), canonical_cap_bytes(att),
                            bytes.fromhex(att.get("verifier_signature") or ""))
    except Exception:
        ok = False
    if not ok:
        raise HardCapRefused("hard-cap signature invalid (forged/tampered); refusing")
    if evidence_bytes is not None and not hmac.compare_digest(
            hashlib.sha256(evidence_bytes).hexdigest(),
            str(att["evidence_sha256"]).lower()):
        raise HardCapRefused("hard-cap evidence hash mismatch; refusing")
    if att["cap_micro"] > remaining_micro:
        raise HardCapRefused(f"hard cap {att['cap_micro']} > remaining "
                             f"{remaining_micro} micro; refusing")
    return att["cap_micro"]

class AuditSinkError(Exception): pass

class FileAuditSink:
    """TEST DOUBLE ONLY; NOT production-grade independent tamper
    resistance. Ledger refuses unfreeze unless allow_test_audit_sink."""
    production_grade = False
    def __init__(self, path, key):
        if not isinstance(key, (bytes, bytearray)) or len(key) < 32:
            raise AuditSinkError("audit key must be >=32 bytes")
        self.path, self.key = path, bytes(key)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    def _sign(self, body):
        return hmac.new(self.key, json.dumps(body, ensure_ascii=False,
                        sort_keys=True).encode(), hashlib.sha256).hexdigest()
    def entries(self):
        if not os.path.isfile(self.path): return []
        return [json.loads(l) for l in open(self.path, encoding="utf-8") if l.strip()]
    def append(self, event):
        ents = self.entries()
        prev = ents[-1]["entry_hash"] if ents else "GENESIS"
        body = {"seq": len(ents) + 1, "prev_hash": prev, **event}
        body["entry_hash"] = hashlib.sha256(json.dumps(body,
            ensure_ascii=False, sort_keys=True).encode()).hexdigest()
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
            if e.get("seq") != i or e.get("prev_hash") != prev: return False
            body = {k: v for k, v in e.items()
                    if k not in ("entry_hash", "signature")}
            if hashlib.sha256(json.dumps(body, ensure_ascii=False,
                    sort_keys=True).encode()).hexdigest() != e.get("entry_hash"):
                return False
            if not hmac.compare_digest(self._sign(
                    {k: e[k] for k in ("seq", "prev_hash", "entry_hash")}),
                    e.get("signature", "")): return False
            prev = e["entry_hash"]
        return True
    def anchor(self):
        ents = self.entries()
        return {"seq": ents[-1]["seq"],
                "entry_hash": ents[-1]["entry_hash"]} if ents else None

class RemoteAuditClient:
    """Independent audit service client; key only in service process.
    Pins service public keys (incl. rotated). Any failure => fail closed."""
    production_grade = True
    def __init__(self, base_url, pinned_public_keys_hex, timeout_s=5):
        if not pinned_public_keys_hex:
            raise AuditSinkError("no pinned audit public key; refusing")
        self.base_url = base_url.rstrip("/")
        self.pinned = [bytes.fromhex(h) for h in pinned_public_keys_hex]
        self.timeout_s = timeout_s
    def _req(self, method, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base_url + path, data=data,
            method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            raise AuditSinkError(f"audit service unavailable ({method} {path}): {e}")
    @staticmethod
    def _msg(e):
        return json.dumps({k: e[k] for k in ("seq", "prev_hash", "entry_hash")},
                          sort_keys=True, separators=(",", ":")).encode()
    def _sig_ok(self, e):
        try: sig = bytes.fromhex(e.get("signature", ""))
        except Exception: return False
        return any(ed25519_verify(pk, self._msg(e), sig) for pk in self.pinned)
    def append(self, event):
        r = self._req("POST", "/append", {"event": event})
        if not self._sig_ok(r):
            raise AuditSinkError("audit receipt signature invalid; refusing")
        return {"seq": r["seq"], "entry_hash": r["entry_hash"],
                "signature": r["signature"]}
    def entries(self): return self._req("GET", "/entries")["entries"]
    def verify(self):
        try: ents = self.entries()
        except AuditSinkError: return False
        prev = "GENESIS"
        for i, e in enumerate(ents, 1):
            if e.get("seq") != i or e.get("prev_hash") != prev: return False
            body = {k: v for k, v in e.items()
                    if k not in ("entry_hash", "signature")}
            if hashlib.sha256(json.dumps(body, ensure_ascii=False,
                    sort_keys=True).encode()).hexdigest() != e.get("entry_hash"):
                return False
            if not self._sig_ok(e): return False
            prev = e["entry_hash"]
        return True
    def anchor(self):
        a = self._req("GET", "/anchor")
        if a.get("seq") is None: return None
        if not self._sig_ok(a):
            raise AuditSinkError("audit anchor signature invalid; refusing")
        return {"seq": a["seq"], "entry_hash": a["entry_hash"]}
