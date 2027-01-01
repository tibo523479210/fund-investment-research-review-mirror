"""Independent append-only audit service (SUPPLEMENT-002/003).

SUPPLEMENT-003 F1: client events containing server-reserved fields
(seq/prev_hash/entry_hash/signature/_client/_nonce or any _-prefixed
key) are REJECTED before any write; server alone generates them.
Existing chain seq/prev_hash continuity is verified before append;
a broken chain refuses append (no chain pollution). Nonce replay
check for non-append endpoints is cross-process file-locked.

Deployable on an independent host. Security architecture:
- Bind host configurable. Non-loopback bind REFUSES to start without
  TLS server cert/key AND mTLS client CA (fail closed). Plaintext is
  accepted only on loopback with explicit --allow-plaintext-loopback
  (local tests; NOT production).
- Every request authenticated by Ed25519 signature over
  method|path|sha256(body)|timestamp|nonce, client identity from a
  service-side registry file {client_id:{role,public_key_hex}}.
  Roles are disjoint: writer=/append, reader=/entries|/anchor|/pubkeys,
  admin=/rotate. A writer credential cannot read or rotate, etc.
- Replay: timestamp skew <=300s; nonce single-use (append nonces are
  persisted inside entries; other nonces in replay log, fsynced).
- DoS bounds: body <=64KiB, per-client+IP rate limit, socket timeout.
- Concurrency: in-process lock + cross-process file lock around
  seq assignment/append/rotate; seq unique and gapless.
- Receipt only AFTER write+fsync(file)+fsync(dir) succeed; on
  persistence failure the partial write is truncated back and 503 is
  returned with NO signed receipt.
- WORM interface: no update/delete endpoints (405). Production WORM
  storage (object-lock bucket / append-only volume) is a deployment
  requirement documented in REPORT.md; this service alone on a
  mutable disk is not claimed WORM.
Signing seed lives only in service data dir (0600); ledger/executor
holds only its own writer/reader client seeds, never the audit key.
"""
import argparse, fcntl, hashlib, json, os, ssl, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from budget_guard import ed25519_sign, ed25519_public_key, ed25519_verify

MAX_BODY = 65536
SKEW_S = 300
ROLES = {"/append": "writer", "/entries": "reader", "/anchor": "reader",
         "/pubkeys": "reader", "/rotate": "admin"}
# Server-reserved entry fields: generated ONLY by the service.
# Client events carrying any of these (or any "_"-prefixed key, the
# server namespace) are rejected; never merged/overwritten.
RESERVED_EVENT_FIELDS = frozenset(
    {"seq", "prev_hash", "entry_hash", "signature", "_client", "_nonce"})

def validate_client_event(event):
    if not isinstance(event, dict):
        raise PermissionError("audit event must be a JSON object; refusing")
    bad = sorted(k for k in event
                 if not isinstance(k, str) or k in RESERVED_EVENT_FIELDS
                 or k.startswith("_"))
    if bad:
        raise PermissionError(
            f"audit event contains server-reserved fields {bad}; refusing")

def request_message(method, path, body, ts, nonce):
    return "|".join([method, path, hashlib.sha256(body).hexdigest(),
                     str(ts), nonce]).encode()

class AuditStore:
    def __init__(self, data_dir, identities):
        self.dir = data_dir; os.makedirs(data_dir, exist_ok=True)
        self.identities = identities
        self.log_path = os.path.join(data_dir, "audit.log.jsonl")
        self.keys_path = os.path.join(data_dir, "keys.json")
        self.replay_path = os.path.join(data_dir, "replay.log")
        self._lock = threading.RLock()
        if os.path.isfile(self.keys_path):
            self.keys = json.load(open(self.keys_path))
        else:
            self.keys = {"current_seed_hex": os.urandom(32).hex(),
                         "history_pubkeys_hex": []}
            self._save_keys()
    def _save_keys(self):
        fd = os.open(self.keys_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.keys, f); f.flush(); os.fsync(f.fileno())
        os.chmod(self.keys_path, 0o600); self._fsync_dir()
    def _fsync_dir(self):
        fd = os.open(self.dir, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    @property
    def seed(self): return bytes.fromhex(self.keys["current_seed_hex"])
    def pubkeys(self):
        cur = ed25519_public_key(self.seed).hex()
        return {"current": cur, "all": self.keys["history_pubkeys_hex"] + [cur]}
    def entries(self):
        if not os.path.isfile(self.log_path): return []
        return [json.loads(l) for l in open(self.log_path) if l.strip()]
    def _sign(self, body):
        msg = json.dumps({k: body[k] for k in ("seq", "prev_hash", "entry_hash")},
                         sort_keys=True, separators=(",", ":")).encode()
        return ed25519_sign(self.seed, msg).hex()
    def _file_lock(self):
        lf = open(os.path.join(self.dir, ".append.lock"), "a+")
        fcntl.flock(lf, fcntl.LOCK_EX); return lf
    def append(self, event, client_id, nonce):
        validate_client_event(event)  # before lock/write: zero pollution
        with self._lock:
            lf = self._file_lock()
            try:
                ents = self.entries()
                # verify existing chain continuity before extending it
                prev = "GENESIS"
                for i, e in enumerate(ents, 1):
                    if e.get("seq") != i or e.get("prev_hash") != prev:
                        raise PermissionError(
                            "existing audit chain seq/prev_hash broken; "
                            "refusing append")
                    prev = e["entry_hash"]
                if any(e.get("_nonce") == nonce and e.get("_client") == client_id
                       for e in ents):
                    raise PermissionError("replayed nonce")
                # event first, server fields last: server values win even
                # if validation above is ever bypassed (defence in depth)
                body = {**event, "seq": len(ents) + 1, "prev_hash": prev,
                        "_client": client_id, "_nonce": nonce}
                body["entry_hash"] = hashlib.sha256(json.dumps(
                    body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
                body["signature"] = self._sign(body)
                line = (json.dumps(body, ensure_ascii=False) + "\n").encode()
                orig = os.path.getsize(self.log_path) if os.path.isfile(self.log_path) else 0
                try:
                    fd = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                    try:
                        os.write(fd, line); os.fsync(fd)
                    finally: os.close(fd)
                    self._fsync_dir()
                except OSError:
                    # persistence failed: roll back partial write, NO receipt
                    try:
                        fd = os.open(self.log_path, os.O_WRONLY)
                        try: os.ftruncate(fd, orig); os.fsync(fd)
                        finally: os.close(fd)
                    except OSError: pass
                    raise
                return body
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN); lf.close()
    def anchor(self):
        ents = self.entries()
        if not ents: return {"seq": None}
        last = ents[-1]
        return {"seq": last["seq"], "prev_hash": last["prev_hash"],
                "entry_hash": last["entry_hash"], "signature": last["signature"]}
    def check_and_record_nonce(self, client_id, nonce):
        with self._lock:
            lf = self._file_lock()  # cross-process: nonce race-safe
            try:
                return self._check_and_record_nonce_locked(client_id, nonce)
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN); lf.close()
    def _check_and_record_nonce_locked(self, client_id, nonce):
            seen = set()
            if os.path.isfile(self.replay_path):
                seen = {l.strip() for l in open(self.replay_path) if l.strip()}
            key = f"{client_id}:{nonce}"
            if key in seen: raise PermissionError("replayed nonce")
            fd = os.open(self.replay_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, (key + "\n").encode()); os.fsync(fd)
            finally: os.close(fd)
            self._fsync_dir()
    def rotate(self):
        with self._lock:
            lf = self._file_lock()
            try:
                self.keys["history_pubkeys_hex"].append(
                    ed25519_public_key(self.seed).hex())
                self.keys["current_seed_hex"] = os.urandom(32).hex()
                self._save_keys()
                return self.pubkeys()
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN); lf.close()

class RateLimiter:
    def __init__(self, limit=120, window=60):
        self.limit, self.window, self.hits = limit, window, {}
        self._lock = threading.Lock()
    def allow(self, key):
        now = time.time()
        with self._lock:
            h = [t for t in self.hits.get(key, []) if now - t < self.window]
            if len(h) >= self.limit:
                self.hits[key] = h; return False
            h.append(now); self.hits[key] = h; return True

def make_handler(store, rate_limit=120):
    limiter = RateLimiter(rate_limit)
    class H(BaseHTTPRequestHandler):
        timeout = 10
        def log_message(self, *a): pass
        def _send(self, code, obj):
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
        def _auth(self, method, body):
            """Return client_id or raise PermissionError. Role-checked."""
            cid = self.headers.get("X-Audit-Client") or ""
            ts = self.headers.get("X-Audit-Timestamp") or ""
            nonce = self.headers.get("X-Audit-Nonce") or ""
            sig = self.headers.get("X-Audit-Signature") or ""
            ident = store.identities.get(cid)
            if not ident: raise PermissionError("unknown client")
            if ident.get("role") != ROLES.get(self.path):
                raise PermissionError("role not permitted for endpoint")
            try: ts_i = int(ts)
            except ValueError: raise PermissionError("bad timestamp")
            if abs(time.time() - ts_i) > SKEW_S:
                raise PermissionError("timestamp skew")
            if not nonce or len(nonce) > 128:
                raise PermissionError("bad nonce")
            try:
                ok = ed25519_verify(bytes.fromhex(ident["public_key_hex"]),
                    request_message(method, self.path, body, ts, nonce),
                    bytes.fromhex(sig))
            except Exception: ok = False
            if not ok: raise PermissionError("bad signature")
            return cid, nonce
        def _handle(self, method):
            if self.path not in ROLES:
                return self._send(404, {"error": "not found"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY: return self._send(413, {"error": "body too large"})
            body = self.rfile.read(n) if n else b""
            if not limiter.allow(f"{self.client_address[0]}:{self.headers.get('X-Audit-Client','')}"):
                return self._send(429, {"error": "rate limited"})
            try:
                cid, nonce = self._auth(method, body)
                if self.path == "/append":
                    payload = json.loads(body or b"{}")
                    return self._send(200, store.append(payload["event"], cid, nonce))
                store.check_and_record_nonce(cid, nonce)
                if self.path == "/entries":
                    return self._send(200, {"entries": store.entries()})
                if self.path == "/anchor":
                    return self._send(200, store.anchor())
                if self.path == "/pubkeys":
                    return self._send(200, store.pubkeys())
                if self.path == "/rotate":
                    return self._send(200, store.rotate())
            except PermissionError as e:
                return self._send(403, {"error": str(e)})
            except OSError as e:
                return self._send(503, {"error": f"persistence failure, no receipt: {e}"})
            except Exception as e:
                return self._send(400, {"error": str(e)})
        def do_GET(self): self._handle("GET")
        def do_POST(self): self._handle("POST")
        def do_PUT(self): self._send(405, {"error": "append-only"})
        def do_DELETE(self): self._send(405, {"error": "append-only"})
        def do_PATCH(self): self._send(405, {"error": "append-only"})
    return H

def build_server(host, port, store, tls_cert=None, tls_key=None,
                 client_ca=None, allow_plaintext_loopback=False):
    loopback = host in ("127.0.0.1", "::1", "localhost")
    if not loopback and not (tls_cert and tls_key and client_ca):
        raise SystemExit("refusing non-loopback bind without TLS+mTLS "
                         "(--tls-cert --tls-key --client-ca required)")
    if loopback and not tls_cert and not allow_plaintext_loopback:
        raise SystemExit("refusing plaintext even on loopback without "
                         "--allow-plaintext-loopback (local test only)")
    srv = ThreadingHTTPServer((host, port), make_handler(store))
    if tls_cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(tls_cert, tls_key)
        if client_ca:
            ctx.load_verify_locations(cafile=client_ca)
            ctx.verify_mode = ssl.CERT_REQUIRED
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    return srv

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir"); ap.add_argument("port", type=int)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--identities", required=True,
                    help="JSON {client_id:{role,public_key_hex}} service-side")
    ap.add_argument("--tls-cert"); ap.add_argument("--tls-key")
    ap.add_argument("--client-ca")
    ap.add_argument("--allow-plaintext-loopback", action="store_true")
    a = ap.parse_args()
    identities = json.load(open(a.identities))
    srv = build_server(a.host, a.port, AuditStore(a.data_dir, identities),
                       a.tls_cert, a.tls_key, a.client_ca,
                       a.allow_plaintext_loopback)
    print(f"audit service on {a.host}:{a.port} data={a.data_dir} "
          f"tls={bool(a.tls_cert)} mtls={bool(a.client_ca)}", flush=True)
    srv.serve_forever()
