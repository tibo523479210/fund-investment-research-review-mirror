"""Independent append-only (WORM-interface) audit service.

Runs as a SEPARATE process; alone holds the Ed25519 signing seed
(file 0600 in its own data dir). Ledger/executor process never sees it.
Endpoints: POST /append, GET /entries, GET /anchor, GET /pubkeys,
POST /rotate (admin token from service-side file). No update/delete
endpoints exist (405). Entries hash-chained + Ed25519-signed.
Key rotation: new seed generated service-side; old public keys retained
in pubkeys history so old receipts still verify. Recovery: restart
with same data dir reloads chain + keys; anchor unchanged.
Production note: deploy on independent host/WORM storage; local
separate-process deployment proves interface/isolation locally only.
"""
import hashlib, json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from budget_guard import ed25519_sign, ed25519_public_key

class AuditStore:
    def __init__(self, data_dir):
        self.dir = data_dir; os.makedirs(data_dir, exist_ok=True)
        self.log_path = os.path.join(data_dir, "audit.log.jsonl")
        self.keys_path = os.path.join(data_dir, "keys.json")
        if os.path.isfile(self.keys_path):
            self.keys = json.load(open(self.keys_path))
        else:
            self.keys = {"current_seed_hex": os.urandom(32).hex(),
                         "history_pubkeys_hex": [],
                         "admin_token_hex": os.urandom(32).hex()}
            self._save_keys()
    def _save_keys(self):
        fd = os.open(self.keys_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: json.dump(self.keys, f)
        os.chmod(self.keys_path, 0o600)
    @property
    def seed(self): return bytes.fromhex(self.keys["current_seed_hex"])
    def pubkeys(self):
        cur = ed25519_public_key(self.seed).hex()
        return {"current": cur,
                "all": self.keys["history_pubkeys_hex"] + [cur]}
    def entries(self):
        if not os.path.isfile(self.log_path): return []
        return [json.loads(l) for l in open(self.log_path) if l.strip()]
    def _sign(self, body):
        msg = json.dumps({k: body[k] for k in ("seq", "prev_hash", "entry_hash")},
                         sort_keys=True, separators=(",", ":")).encode()
        return ed25519_sign(self.seed, msg).hex()
    def append(self, event):
        ents = self.entries()
        prev = ents[-1]["entry_hash"] if ents else "GENESIS"
        body = {"seq": len(ents) + 1, "prev_hash": prev, **event}
        body["entry_hash"] = hashlib.sha256(json.dumps(
            body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        body["signature"] = self._sign(body)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(body, ensure_ascii=False) + "\n")
            f.flush(); os.fsync(f.fileno())
        return body
    def anchor(self):
        ents = self.entries()
        if not ents: return {"seq": None}
        last = ents[-1]
        return {"seq": last["seq"], "prev_hash": last["prev_hash"],
                "entry_hash": last["entry_hash"],
                "signature": last["signature"]}
    def rotate(self, admin_token_hex):
        import hmac
        if not hmac.compare_digest(admin_token_hex or "",
                                   self.keys["admin_token_hex"]):
            raise PermissionError("bad admin token")
        self.keys["history_pubkeys_hex"].append(
            ed25519_public_key(self.seed).hex())
        self.keys["current_seed_hex"] = os.urandom(32).hex()
        self._save_keys()
        return self.pubkeys()

def make_handler(store):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, code, obj):
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
        def do_GET(self):
            if self.path == "/entries":
                self._send(200, {"entries": store.entries()})
            elif self.path == "/anchor":
                self._send(200, store.anchor())
            elif self.path == "/pubkeys":
                self._send(200, store.pubkeys())
            else: self._send(404, {"error": "not found"})
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/append":
                self._send(200, store.append(payload["event"]))
            elif self.path == "/rotate":
                try: self._send(200, store.rotate(payload.get("admin_token_hex")))
                except PermissionError: self._send(403, {"error": "forbidden"})
            else: self._send(404, {"error": "not found"})
        def do_PUT(self): self._send(405, {"error": "append-only"})
        def do_DELETE(self): self._send(405, {"error": "append-only"})
        def do_PATCH(self): self._send(405, {"error": "append-only"})
    return H

if __name__ == "__main__":
    data_dir, port = sys.argv[1], int(sys.argv[2])
    srv = ThreadingHTTPServer(("127.0.0.1", port),
                              make_handler(AuditStore(data_dir)))
    print(f"audit service on 127.0.0.1:{port} data={data_dir}", flush=True)
    srv.serve_forever()
