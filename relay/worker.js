// ChatGPT -> Muse instruction relay (Cloudflare Worker, single file).
// Secrets (Worker env, never in repo): RELAY_SHARED_SECRET, GITHUB_TOKEN
// Vars: GITHUB_OWNER, GITHUB_REPO, GITHUB_BRANCH (default main)
// Only writes: collaboration/inbox/chatgpt-to-muse/instructions/<task_id>.json (+ .sha256)
// GitHub token: fine-grained PAT, only this repo, Contents read/write. Nothing else.
const MAX_BODY = 64 * 1024;
const TASK_ID_RE = /^[A-Z0-9][A-Z0-9._-]{2,63}$/;
const REQUIRED = ["task_id","parent_task_id","created_at","task_type","target_files",
  "instructions","acceptance_criteria","status","input_commit","output_commit","sha256_manifest"];

function json(status, obj) {
  return new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });
}
function b64(str) { // utf8-safe base64
  const bytes = new TextEncoder().encode(str); let bin = "";
  bytes.forEach(b => bin += String.fromCharCode(b)); return btoa(bin);
}
async function sha256hex(str) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}
function timingSafeEq(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0; for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
export function validateTask(t) {
  if (!t || typeof t !== "object" || Array.isArray(t)) return "body must be a JSON object";
  for (const k of REQUIRED) if (!(k in t)) return `missing field: ${k}`;
  if (!TASK_ID_RE.test(t.task_id)) return "invalid task_id format";
  if (t.status !== "PENDING") return "status must be PENDING";
  if (t.authorization !== "chatgpt") return "authorization must be chatgpt";
  if (!Array.isArray(t.target_files) || t.target_files.some(x => typeof x !== "string" || x.includes("..")))
    return "target_files must be string array without ..";
  if (typeof t.instructions !== "string" || !t.instructions.trim()) return "instructions required";
  if (typeof t.acceptance_criteria !== "string" || !t.acceptance_criteria.trim()) return "acceptance_criteria required";
  if (isNaN(Date.parse(t.created_at))) return "created_at must be ISO date-time";
  return null;
}

export async function handle(request, env, fetchImpl = fetch) {
  const url = new URL(request.url);
  if (request.method === "GET" && url.pathname === "/health") return json(200, { ok: true, service: "instruction-relay" });
  if (request.method !== "POST" || url.pathname !== "/instructions") return json(404, { error: "not found" });
  const auth = request.headers.get("authorization") || "";
  if (!env.RELAY_SHARED_SECRET || !timingSafeEq(auth, `Bearer ${env.RELAY_SHARED_SECRET}`))
    return json(401, { error: "unauthorized" });
  const raw = await request.text();
  if (new TextEncoder().encode(raw).length > MAX_BODY) return json(413, { error: "body too large (64KB max)" });
  let task; try { task = JSON.parse(raw); } catch { return json(400, { error: "invalid JSON" }); }
  const err = validateTask(task); if (err) return json(400, { error: err });

  const owner = env.GITHUB_OWNER, repo = env.GITHUB_REPO, branch = env.GITHUB_BRANCH || "main";
  const base = `https://api.github.com/repos/${owner}/${repo}/contents/collaboration/inbox/chatgpt-to-muse/instructions`;
  const headers = { authorization: `Bearer ${env.GITHUB_TOKEN}`, accept: "application/vnd.github+json",
    "user-agent": "instruction-relay", "content-type": "application/json" };
  const path = `${task.task_id}.json`;
  // Dedup: existing file -> reject, never overwrite history.
  const exist = await fetchImpl(`${base}/${path}?ref=${branch}`, { headers });
  if (exist.status === 200) return json(409, { error: "task_id already exists", task_id: task.task_id });
  if (exist.status !== 404) return json(502, { error: `github check failed: ${exist.status}` });

  const content = JSON.stringify(task, null, 2) + "\n";
  const digest = await sha256hex(content);
  const put = async (p, text, msg) => fetchImpl(`${base}/${p}`, { method: "PUT", headers,
    body: JSON.stringify({ message: msg, content: b64(text), branch }) });
  const r1 = await put(path, content, `instruction ${task.task_id} via relay`);
  if (r1.status !== 201) return json(502, { error: `github write failed: ${r1.status}` });
  const c1 = await r1.json();
  const r2 = await put(`${path}.sha256`, `${digest}  ${path}\n`, `instruction ${task.task_id} sha256 via relay`);
  if (r2.status !== 201) return json(502, { error: `sha256 write failed: ${r2.status}`, task_id: task.task_id });
  console.log(JSON.stringify({ event: "instruction_written", task_id: task.task_id, sha256: digest, at: new Date().toISOString() }));
  return json(201, { ok: true, task_id: task.task_id, path: `collaboration/inbox/chatgpt-to-muse/instructions/${path}`,
    sha256: digest, commit: c1?.commit?.sha || null, status: "PENDING" });
}

// ---- MCP streamable HTTP endpoint: POST /mcp (JSON-RPC 2.0) ----
// For ChatGPT custom MCP connectors (Business/Enterprise/Edu write; Pro read-only fetch).
// Same Bearer shared secret as /instructions. OAuth: ChatGPT MCP supports OAuth 2.1;
// for this single-user relay, Bearer is the documented fallback -- if the client
// requires OAuth discovery, front this Worker with an OAuth provider (see proposal).
const MCP_TOOLS = [
  { name: "submit_instruction", description: "Submit a PENDING task instruction for Muse (writes task JSON + sha256 to the collaboration repo inbox).",
    inputSchema: { type: "object", properties: { task: { type: "object", description: "Full task object: task_id,parent_task_id,created_at,task_type,target_files,instructions,acceptance_criteria,status=PENDING,input_commit,output_commit,sha256_manifest,authorization=chatgpt" } }, required: ["task"] } },
  { name: "get_status", description: "Read collaboration workflow status (status.json + workflow-state.json).",
    inputSchema: { type: "object", properties: {} } },
  { name: "list_submissions", description: "List Muse submission batches in the collaboration repo outbox.",
    inputSchema: { type: "object", properties: {} } },
];
function rpc(id, result) { return json(200, { jsonrpc: "2.0", id: id ?? null, result }); }
function rpcErr(id, code, message) { return json(200, { jsonrpc: "2.0", id: id ?? null, error: { code, message } }); }
function toolText(obj, isError = false) { return { content: [{ type: "text", text: JSON.stringify(obj) }], isError }; }
async function ghGet(env, fetchImpl, path) {
  const owner = env.GITHUB_OWNER, repo = env.GITHUB_REPO, branch = env.GITHUB_BRANCH || "main";
  const r = await fetchImpl(`https://api.github.com/repos/${owner}/${repo}/contents/${path}?ref=${branch}`,
    { headers: { authorization: `Bearer ${env.GITHUB_TOKEN}`, accept: "application/vnd.github+json", "user-agent": "instruction-relay" } });
  if (r.status !== 200) return { error: `github read failed: ${r.status}`, path };
  const data = await r.json();
  if (Array.isArray(data)) return data.map(x => ({ name: x.name, type: x.type, sha: x.sha }));
  try { return JSON.parse(atob(data.content.replace(/\n/g, ""))); } catch { return { error: "unparseable content", path }; }
}
export async function handleMcp(request, env, fetchImpl = fetch) {
  const auth = request.headers.get("authorization") || "";
  if (!env.RELAY_SHARED_SECRET || !timingSafeEq(auth, `Bearer ${env.RELAY_SHARED_SECRET}`))
    return json(401, { error: "unauthorized" });
  const raw = await request.text();
  if (new TextEncoder().encode(raw).length > MAX_BODY) return json(413, { error: "body too large (64KB max)" });
  let msg; try { msg = JSON.parse(raw); } catch { return rpcErr(null, -32700, "parse error"); }
  const { id, method, params } = msg || {};
  if (method === "initialize") return rpc(id, { protocolVersion: params?.protocolVersion || "2025-03-26",
    capabilities: { tools: {} }, serverInfo: { name: "instruction-relay", version: "1.1.0" } });
  if (method === "notifications/initialized") return new Response(null, { status: 202 });
  if (method === "ping") return rpc(id, {});
  if (method === "tools/list") return rpc(id, { tools: MCP_TOOLS });
  if (method === "tools/call") {
    const name = params?.name, args = params?.arguments || {};
    if (name === "submit_instruction") {
      // Reuse the exact /instructions path: same validation, dedup, hashing.
      const inner = new Request("https://relay.internal/instructions", { method: "POST",
        headers: { authorization: auth, "content-type": "application/json" }, body: JSON.stringify(args.task || {}) });
      const r = await handle(inner, env, fetchImpl);
      const body = await r.json();
      return rpc(id, toolText({ http_status: r.status, ...body }, r.status >= 400));
    }
    if (name === "get_status") return rpc(id, toolText({
      status: await ghGet(env, fetchImpl, "collaboration/status.json"),
      workflow: await ghGet(env, fetchImpl, "collaboration/state/workflow-state.json") }));
    if (name === "list_submissions") return rpc(id, toolText(
      await ghGet(env, fetchImpl, "collaboration/outbox/muse-to-chatgpt/submissions")));
    return rpcErr(id, -32602, `unknown tool: ${name}`);
  }
  return rpcErr(id, -32601, `method not found: ${method}`);
}

export default { fetch: (req, env) => new URL(req.url).pathname === "/mcp" ? handleMcp(req, env) : handle(req, env) };

