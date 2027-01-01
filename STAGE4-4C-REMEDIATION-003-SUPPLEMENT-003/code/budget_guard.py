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
F4 Hard cap (SUPPLEMENT-002): bare dict / caller evidence_ref+signature
never sufficient. Production requires (a) actual evidence MATERIAL
bytes whose parsed fields match the attestation exactly, (b) trusted
verifier signature, (c) provider/account/subkey matching TRUSTED
expected values (not attestation self-claim), (d) cap_kind explicit:
only a provider PER-REQUEST cap <= remaining and <= CNY1 can bound a
single request; cumulative account/subkey caps do NOT guarantee a
single request <= CNY1 (provider-side already-spent is not bound by
the ceiling figure), (e) revocation/quota-version check against a
trusted registry, (f) synthetic evidence refused in production.
No real provider evidence exists here => production sends refused.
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

_PROTECTED_LOAD_TOKEN = object()  # only from_protected_file holds this

class TrustedBudgetConfig:
    """Hash-pinned protected config; immutable; no caller setters.
    SUPPLEMENT-003 F2: trusted=True can ONLY be minted by
    from_protected_file (private load token); direct construction with
    trusted=True is refused. Provenance (source path + pinned/source
    SHA256) is recorded and re-verifiable: verify_provenance() re-reads
    the file, so post-load replacement is detected. Direct construction
    is test-only (trusted=False, no provenance)."""
    __slots__ = ("template_overhead_tokens", "max_input_token_bound",
                 "provider_hidden_prompt_allowance_tokens", "trusted",
                 "_source_path", "_source_sha256", "_pinned_sha256", "_frozen")
    def __init__(self, template_overhead_tokens, max_input_token_bound=10000,
                 provider_hidden_prompt_allowance_tokens=None, trusted=False,
                 _load_token=None, _source_path=None, _source_sha256=None,
                 _pinned_sha256=None):
        if trusted is True and _load_token is not _PROTECTED_LOAD_TOKEN:
            raise TrustedConfigError(
                "trusted=True only via from_protected_file; direct "
                "construction refused")
        if trusted not in (True, False):
            raise TrustedConfigError("trusted must be bool")
        for name, v in (("template_overhead_tokens", template_overhead_tokens),
                        ("max_input_token_bound", max_input_token_bound)):
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise TrustedConfigError(f"{name} must be non-negative int")
        if max_input_token_bound <= 0:
            raise TrustedConfigError("max_input_token_bound must be > 0")
        if provider_hidden_prompt_allowance_tokens is not None and (
                not isinstance(provider_hidden_prompt_allowance_tokens, int)
                or isinstance(provider_hidden_prompt_allowance_tokens, bool)
                or provider_hidden_prompt_allowance_tokens < 0):
            raise TrustedConfigError(
                "provider_hidden_prompt_allowance_tokens must be "
                "non-negative int or None")
        self.template_overhead_tokens = template_overhead_tokens
        self.max_input_token_bound = max_input_token_bound
        # None => unknown hidden prompt => -1 sentinel, fail closed
        self.provider_hidden_prompt_allowance_tokens = \
            -1 if provider_hidden_prompt_allowance_tokens is None \
            else provider_hidden_prompt_allowance_tokens
        self.trusted = trusted
        self._source_path = _source_path
        self._source_sha256 = _source_sha256
        self._pinned_sha256 = _pinned_sha256
        self._frozen = True
    def __setattr__(self, k, v):
        if getattr(self, "_frozen", False):
            raise TrustedConfigError("TrustedBudgetConfig is immutable")
        object.__setattr__(self, k, v)
    @classmethod
    def from_protected_file(cls, path, pinned_sha256):
        if not pinned_sha256 or not isinstance(pinned_sha256, str):
            raise TrustedConfigError("pinned_sha256 required; refusing")
        try:
            raw = open(path, "rb").read()
        except OSError as e:
            raise TrustedConfigError(f"trusted config unreadable ({e}); refusing")
        digest = hashlib.sha256(raw).hexdigest()
        if not hmac.compare_digest(digest, pinned_sha256.lower()):
            raise TrustedConfigError("trusted config hash mismatch; refusing")
        try:
            d = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise TrustedConfigError(f"trusted config unparseable ({e}); refusing")
        if not isinstance(d, dict) or "template_overhead_tokens" not in d:
            raise TrustedConfigError("trusted config missing fields; refusing")
        return cls(d["template_overhead_tokens"],
                   d.get("max_input_token_bound", 10000),
                   d.get("provider_hidden_prompt_allowance_tokens"),
                   trusted=True, _load_token=_PROTECTED_LOAD_TOKEN,
                   _source_path=os.path.abspath(path),
                   _source_sha256=digest,
                   _pinned_sha256=pinned_sha256.lower())
    def verify_provenance(self):
        """Re-read source file; raise unless trusted, provenance present,
        file hash still == pinned == source, and parsed fields still
        equal this object's values (post-load replacement detected)."""
        if self.trusted is not True:
            raise TrustedConfigError("config not trusted (test-only); refusing")
        if not (self._source_path and self._source_sha256
                and self._pinned_sha256):
            raise TrustedConfigError("config provenance missing; refusing")
        if not hmac.compare_digest(self._source_sha256, self._pinned_sha256):
            raise TrustedConfigError("config source/pinned hash differ; refusing")
        try:
            raw = open(self._source_path, "rb").read()
        except OSError as e:
            raise TrustedConfigError(f"trusted config gone ({e}); refusing")
        if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),
                                   self._pinned_sha256):
            raise TrustedConfigError(
                "trusted config file replaced/hash mismatch; refusing")
        d = json.loads(raw.decode("utf-8"))
        cur = {"template_overhead_tokens": self.template_overhead_tokens,
               "max_input_token_bound": self.max_input_token_bound,
               "provider_hidden_prompt_allowance_tokens":
                   None if self.provider_hidden_prompt_allowance_tokens < 0
                   else self.provider_hidden_prompt_allowance_tokens}
        file_vals = {"template_overhead_tokens": d.get("template_overhead_tokens"),
                     "max_input_token_bound": d.get("max_input_token_bound", 10000),
                     "provider_hidden_prompt_allowance_tokens":
                         d.get("provider_hidden_prompt_allowance_tokens")}
        if cur != file_vals:
            raise TrustedConfigError("config values != protected file; refusing")
        return True

AUTH_FIELDS = ("authorization_id", "authorizer_id", "reviewer_id",
               "executor_id", "scope", "research_key", "freeze_id",
               "reason", "issued_at", "expires_at", "nonce")
def canonical_auth_bytes(auth):
    return json.dumps({k: auth.get(k) for k in AUTH_FIELDS},
        ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

CAP_FIELDS = ("attestation_id", "provider", "account_id_hash",
              "subkey_id_hash", "cap_micro", "cap_kind", "currency",
              "scope_research_key", "scope_model", "evidence_ref",
              "evidence_sha256", "evidence_source_type",
              "verification_method", "quota_version", "verifier_id",
              "issued_at", "expires_at", "nonce")
CAP_KINDS = ("per_request", "cumulative_account", "cumulative_subkey")
EVIDENCE_SOURCE_TYPES = ("provider_api_readback",
                         "provider_console_export", "synthetic_test")
VERIFICATION_METHODS = ("provider_api_readback",
                        "provider_console_export_reviewed", "synthetic_test")
def canonical_cap_bytes(att):
    return json.dumps({k: att.get(k) for k in CAP_FIELDS},
        ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

class HardCapRefused(Exception): pass

def verify_hard_cap_attestation(att, trusted_verifiers, *, research_key,
                                model, remaining_micro, now,
                                evidence_bytes=None, production=True,
                                expected_provider=None,
                                expected_account_id_hash=None,
                                expected_subkey_id_hash=None,
                                revocation_registry=None):
    """Verify provider hard-cap evidence. Returns dict distinguishing
    local reservation / provider cumulative cap / provider per-request
    cap; raises HardCapRefused (zero send) on any gap.

    production=True (default): evidence material REQUIRED and parsed;
    synthetic evidence refused; expected provider/account/subkey must
    be supplied from trusted config and match; revocation registry
    (trusted: {"revoked_attestation_ids":[...],
    "revoked_evidence_sha256":[...], "quota_versions":{account_hash: v}})
    required and checked -- quota change (version mismatch) or
    revocation invalidates. Only cap_kind=per_request with
    cap<=min(remaining, CNY1) is accepted as single-request bound;
    cumulative caps are reported but REFUSED as single-request proof.
    """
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
    if att["cap_kind"] not in CAP_KINDS:
        raise HardCapRefused(f"cap_kind {att['cap_kind']!r} unknown; refusing")
    if att["evidence_source_type"] not in EVIDENCE_SOURCE_TYPES or \
            att["verification_method"] not in VERIFICATION_METHODS:
        raise HardCapRefused("evidence source/verification method unknown; refusing")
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
    # --- evidence material: caller-supplied ref+signature NOT enough ---
    if evidence_bytes is None:
        raise HardCapRefused("evidence material missing; evidence_ref alone "
                             "never proves provider quota; refusing")
    if not hmac.compare_digest(hashlib.sha256(evidence_bytes).hexdigest(),
                               str(att["evidence_sha256"]).lower()):
        raise HardCapRefused("hard-cap evidence hash mismatch; refusing")
    try:
        ev = json.loads(evidence_bytes.decode("utf-8"))
    except Exception:
        raise HardCapRefused("evidence material not parseable JSON record; refusing")
    for f in ("provider", "account_id_hash", "subkey_id_hash", "cap_micro",
              "cap_kind", "currency", "quota_version", "evidence_source_type"):
        if ev.get(f) != att[f]:
            raise HardCapRefused(f"evidence material field {f} != attestation; refusing")
    if production:
        if att["evidence_source_type"] == "synthetic_test" or \
                att["verification_method"] == "synthetic_test":
            raise HardCapRefused("synthetic evidence refused in production; "
                                 "no real provider evidence => no real request")
        for name, exp, got in (("provider", expected_provider, att["provider"]),
                               ("account", expected_account_id_hash, att["account_id_hash"]),
                               ("subkey", expected_subkey_id_hash, att["subkey_id_hash"])):
            if not exp:
                raise HardCapRefused(f"trusted expected {name} not configured; refusing")
            if exp != got:
                raise HardCapRefused(f"attestation {name} != trusted expected; refusing")
        if revocation_registry is None:
            raise HardCapRefused("trusted revocation registry not configured; refusing")
    if revocation_registry is not None:
        if att["attestation_id"] in revocation_registry.get("revoked_attestation_ids", []):
            raise HardCapRefused("hard-cap attestation revoked; refusing")
        if str(att["evidence_sha256"]).lower() in \
                [str(x).lower() for x in revocation_registry.get("revoked_evidence_sha256", [])]:
            raise HardCapRefused("hard-cap evidence revoked; refusing")
        qv = (revocation_registry.get("quota_versions") or {}).get(att["account_id_hash"])
        if qv is not None and qv != att["quota_version"]:
            raise HardCapRefused("provider quota changed (quota_version mismatch); "
                                 "attestation invalidated; refusing")
    # --- single-request semantics ---
    if att["cap_kind"] != "per_request":
        raise HardCapRefused(
            f"cap_kind={att['cap_kind']} is a cumulative ceiling, not a "
            "per-request cap: it does not bound provider-side already-spent "
            "nor guarantee single request <= CNY1; refusing as single-request proof")
    if att["cap_micro"] > 1_000_000:
        raise HardCapRefused("per-request cap > CNY1; cannot guarantee single "
                             "request <= CNY1; refusing")
    if att["cap_micro"] > remaining_micro:
        raise HardCapRefused(f"per-request cap {att['cap_micro']} > remaining "
                             f"{remaining_micro} micro; refusing")
    return {"per_request_cap_micro": att["cap_micro"],
            "cap_kind": att["cap_kind"], "provider": att["provider"],
            "production_evidence": production}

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
        if not isinstance(event, dict) or any(
                not isinstance(k, str) or k.startswith("_") or k in
                ("seq", "prev_hash", "entry_hash", "signature") for k in event):
            raise AuditSinkError("audit event contains reserved fields; refusing")
        ents = self.entries()
        prev = ents[-1]["entry_hash"] if ents else "GENESIS"
        body = {**event, "seq": len(ents) + 1, "prev_hash": prev}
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
    """Independent audit service client (SUPPLEMENT-002).

    Holds ONLY its own client seeds (writer for /append, reader for
    reads -- separate identities/roles), never the audit signing key.
    Pins service public keys. https required for non-loopback;
    plaintext http only loopback + explicit allow flag (local test).
    Optional TLS CA / client cert for mTLS. Any failure fail-closed.
    """
    production_grade = True
    def __init__(self, base_url, pinned_public_keys_hex, *,
                 writer_client_id=None, writer_seed=None,
                 reader_client_id=None, reader_seed=None,
                 timeout_s=5, ca_file=None, client_cert=None,
                 client_key=None, allow_plaintext_loopback=False):
        import urllib.parse, ssl as _ssl
        if not pinned_public_keys_hex:
            raise AuditSinkError("no pinned audit public key; refusing")
        u = urllib.parse.urlparse(base_url)
        loopback = u.hostname in ("127.0.0.1", "::1", "localhost")
        if u.scheme == "http" and not (loopback and allow_plaintext_loopback):
            raise AuditSinkError("plaintext audit URL refused (https required; "
                                 "http only loopback local test with explicit flag)")
        if u.scheme not in ("http", "https"):
            raise AuditSinkError("audit URL scheme refused")
        self.base_url = base_url.rstrip("/")
        self.pinned = [bytes.fromhex(h) for h in pinned_public_keys_hex]
        self.timeout_s = timeout_s
        self.creds = {}
        if writer_client_id: self.creds["writer"] = (writer_client_id, writer_seed)
        if reader_client_id: self.creds["reader"] = (reader_client_id, reader_seed)
        self._ssl_ctx = None
        if u.scheme == "https":
            self._ssl_ctx = _ssl.create_default_context(cafile=ca_file)
            if client_cert:
                self._ssl_ctx.load_cert_chain(client_cert, client_key)
    def _req(self, method, path, payload=None):
        import time as _time, secrets as _secrets
        role = "writer" if path == "/append" else "reader"
        if role not in self.creds:
            raise AuditSinkError(f"no {role} audit credential configured; refusing")
        cid, seed = self.creds[role]
        data = json.dumps(payload).encode() if payload is not None else b""
        ts, nonce = str(int(_time.time())), _secrets.token_hex(16)
        msg = "|".join([method, path, hashlib.sha256(data).hexdigest(),
                        ts, nonce]).encode()
        sig = ed25519_sign(seed, msg).hex()
        req = urllib.request.Request(
            self.base_url + path, data=data if payload is not None else None,
            method=method, headers={"Content-Type": "application/json",
                "X-Audit-Client": cid, "X-Audit-Timestamp": ts,
                "X-Audit-Nonce": nonce, "X-Audit-Signature": sig})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s,
                                        context=self._ssl_ctx) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            raise AuditSinkError(f"audit service unavailable/rejected ({method} {path}): {e}")
    @staticmethod
    def _msg(e):
        return json.dumps({k: e[k] for k in ("seq", "prev_hash", "entry_hash")},
                          sort_keys=True, separators=(",", ":")).encode()
    def _sig_ok(self, e):
        try: sig = bytes.fromhex(e.get("signature", ""))
        except Exception: return False
        return any(ed25519_verify(pk, self._msg(e), sig) for pk in self.pinned)
    def append(self, event):
        if not isinstance(event, dict) or any(
                not isinstance(k, str) or k.startswith("_") or k in
                ("seq", "prev_hash", "entry_hash", "signature") for k in event):
            raise AuditSinkError("audit event contains reserved fields; refusing")
        r = self._req("POST", "/append", {"event": event})
        if not self._sig_ok(r):
            raise AuditSinkError("audit receipt signature invalid (forged receipt); refusing")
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
