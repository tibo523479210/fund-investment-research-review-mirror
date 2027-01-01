# ChatGPT 接入方式技术方案（2027-01-01 调研落地）

状态：已按 2027-01-01 ChatGPT 独立审查意见整改，待 ChatGPT 复审验收。双向闭环**尚未完成**，本文不宣布打通。当前优先 B 档半自动方案；A 档保留为未来可选升级路径。
保留资产：现有 Cloudflare Worker、OpenAPI、部署配置、9/9 安全测试全部保留，未推倒重建。

## 一、逐项验证表（不可互相替代）

| 接入方式 | 当前可用性（2027-01-01） | 计划限制 | 能否在当前普通对话直接调用 | 写入能力 |
|---|---|---|---|---|
| Custom GPT + Actions (OpenAPI) | 已退役：个人 Free/Plus/Pro 不能新建 GPT | 存量 GPT 亦在停用 | 否（需另开 GPT） | 原可写，现不可新建 |
| 自定义 MCP Server（远程） | 正式支持，streamable HTTP | 全读写仅 Business/Enterprise/Edu（官方帮助文档）；Pro 帮助文档未明确列为支持自定义 MCP，只读 fetch 说法证据不一致、不得标注为官方明确支持，须以具体账户实测为准；Free/Go/Plus 帮助文档未列，定价页 Free 无 developer mode | 已连接时普通对话可调用；但 Free 连不上自定义服务器 | Business+ 可写，Pro 未证实，Free 不可连 |
| GitHub Connector（官方插件） | 官方连接器存在 | 依计划与工作区授权；私有仓库网页端实测连不上（本项目已验证） | 已连接时可 | 以官方权限为准，未验证可写本仓库 |
| 官方插件/App（目录内） | 普通对话可调用已连接插件 | 目录内应用，非自定义 | 是 | 仅应用自身功能，不能写任意仓库路径 |
| OpenAI API Responses + MCP | API 正式支持 MCP 工具 | 按 API 用量付费，需 API Key | 否（独立智能体，非当前对话） | 可写（经本 Worker） |

结论：**当前 Free 普通对话无法直接调用自定义 MCP/Action 写入**。不是配置问题，是计划权限问题。任何「换个名字就能连」的说法不成立，五种方式权限模型互不替代。

## 二、最小改造（已完成，本地实测）

给现有 Worker 增加 MCP streamable HTTP 端点 `POST /mcp`（JSON-RPC 2.0）：
- `initialize` / `ping` / `tools/list` / `tools/call`
- 工具 `submit_instruction`（写）：内部复用原 `/instructions` 全部校验、去重、SHA256 旁文件逻辑，零规则分叉
- 工具 `get_status`（读）：status.json + workflow-state.json
- 工具 `list_submissions`（读）：outbox 提交批次清单
- 认证：Bearer 共享密钥（与原端点同一 secret）。OAuth 说明：ChatGPT MCP 客户端支持 OAuth 2.1；单用户场景 Bearer 为文档化回退，若客户端强制 OAuth 发现，需在 Worker 前加 OAuth 提供方（如 Cloudflare Access / 自建授权服务器），属后续可选改造，未做。
- 测试：原 9 项回归全过；新增 MCP 9 项全过（未授权 401、initialize、tools/list 三工具、写入 201+哈希、重复 409、非法 400、get_status、list_submissions、未知工具错误）。node mock GitHub API，无真实令牌。

部署不变：同一 Worker、同一 wrangler 配置、两个 secret（共享密钥 + 仅本仓库 Contents 读写的 fine-grained PAT），Cloudflare 免费额度足够。

## 三、替代架构三档

### A. Business 工作区 + MCP 全闭环（真自动）
- 做法：升级/新建 ChatGPT Business 工作区。按当前官方流程：ChatGPT **网页端**打开 chatgpt.com/plugins → ＋ → Add custom MCP server（无需再开 Developer Mode 开关，逐个接受风险提示）。**Business 只有管理员/所有者可以创建和发布自定义 MCP 应用**，普通成员不能自行添加；移动端 App 不能添加自定义 MCP 服务器，只能在网页端连接。连接 `https://<worker>/mcp` 后当前对话直接调 submit_instruction 下发、get_status/list_submissions 读结果；Muse 轮询执行回提交，ChatGPT 再读审查。
- 费用：Business 按席位月费（以官网现价为准，约每席每月数十美元量级，签约前核价）+ Cloudflare 免费。
- 权限：工作区管理员/所有者创建发布、MCP 写工具需管理员放行、GitHub PAT 最小权限不变。
- 风险：席位费用、管理员策略变更、OAuth 兼容性需实测（Bearer 是否被客户端接受，部署时验证，不行加 OAuth 前置）。

### B. 当前 Free 半自动（零费用，立即可用）
- 做法：ChatGPT 读公开镜像审查 → 输出完整指令 JSON → 用户一次粘贴发给 Muse 落仓库（或 GitHub 网页建文件）→ **人工授权**：Muse 向用户报 task_id 与内容 SHA256，用户明确确认后 Muse 本地运行 authorize_task.py 生成签名授权记录 → 轮询器验证签名授权后执行 → 新批次同步公开镜像 → ChatGPT 读审查。循环往复。
- 授权链（2027-01-01 B 档整改）：完整性（SHA256 旁文件）、身份认证（本地密钥 HMAC-SHA256 签名，密钥存仓库外 ~/.config/collab-auth/secret、权限 600、不入仓库/镜像）、执行授权（签名记录绑定 task_id+内容哈希+scope+有效期+唯一 auth_id，一授权一任务一哈希）三者严格分离。ChatGPT 生成 JSON、GitHub 文件写入权限、authorization.source=chatgpt 均不构成执行授权；无有效签名授权一律拒绝并记审计事件（state/audit-log）。已执行 task_id 永久禁止重复，改哈希不能激活旧 ID，授权可撤销（revocations/）。
- 费用：零。权限：无新增。用户每轮只粘贴一次，不逐段复制代码报告。
- 风险：用户是中继点（不可消除，Free 权限所限）；指令完整性靠 Worker/轮询校验与哈希兜底；公开镜像只放审查材料，敏感扫描后同步。

### C. OpenAI API Responses + MCP 独立智能体（非当前对话）
- 做法：用 API 建审查智能体，经 MCP 调本 Worker 读写；当前 ChatGPT 对话不参与，审查上下文需另行喂入。
- 费用：API 按 token 付费 + Key 管理。风险：密钥保管、审查质量与当前对话不一致、双份上下文维护。不推荐作为主通道，仅备选。

推荐：先用 B 立即跑通真实闭环（fix5 审查即第一轮），同时评估 A 的席位费用决定是否升级真自动。C 不做。

## 四、部署步骤（A/B 共用 Worker）
1. Cloudflare 免费账号，`wrangler deploy` 本目录 worker.js。
2. 填两个 secret：RELAY_SHARED_SECRET（自编长随机串）、GITHUB_TOKEN（fine-grained PAT，仅协作仓库 Contents 读写）。密钥不进仓库、不发 ChatGPT 对话。
3. B 档：无需连 ChatGPT；指令 JSON 经用户粘贴入仓库后，用户确认 task_id+SHA256，Muse 运行 authorize_task.py 生成签名授权，轮询验证后执行。
4. A 档：Business 管理员/所有者在 ChatGPT 网页端 chatgpt.com/plugins → Add custom MCP server，填 Worker /mcp 地址与认证，发无害测试指令验证写入。移动端不能添加。

## 五、安全风险
- 共享密钥泄露 = 可写任务目录（不能改源码、不能读令牌、任务不执行任意 Shell，白名单执行器兜底）；泄露即轮换 secret。
- GitHub PAT 范围锁死单仓库 Contents，泄露影响限于协作仓库。
- 公开镜像：只同步审查批次，敏感扫描后发布，关闭等用户确认。
- MCP 写工具与 REST 端点同一校验链，无第二套规则可绕。

## 六、真实闭环验证计划
1. ChatGPT 读镜像 FIX5-SUBMIT-001 出审查结论 + 指令 JSON（B 档）或经 MCP 直接 submit（A 档）。
2. 指令入仓库 → 轮询发现 PENDING → 执行 → 新批次提交私有仓库并同步镜像。
3. ChatGPT 读新批次复审，给出 PASS/FAIL/新指令。
4. 全程记录 task_id、commit、SHA256、状态转换；任一环失败如实标记，不宣布完成。

## 七、安全审计整改（2027-01-01，代码级）

- **完整性与授权分离**：SHA256 旁文件只证明文件写入后未被篡改，不证明任务经授权。执行授权只来自用户人工确认后本地生成的 HMAC 签名授权记录（见 B 档授权链）；Worker Bearer 只证明写入通道身份，authorization.source 只是自述元数据，两者都不构成执行授权。轮询强制旁文件完整性 + 签名授权双过，缺一拒绝。
- **防重放/有效期/幂等**：task_id 文件已存在时 Worker 返回 409 永不覆盖；轮询以持久化 task-index.json 记录已处理 task_id 与内容 SHA256，重启不重复执行，同 task_id 内容被改写判定为重放拒绝。任务有效期：expires_at 显式给出时 Worker 与轮询双重校验（过期、超 created_at 30 天拒绝）；未给出时轮询按 created_at+30 天默认过期。created_at 超前 24 小时以上拒绝。
- **路径穿越/符号链接/参数注入**：task_id 正则白名单且文件名必须与 task_id 一致；指令文件或旁文件为符号链接直接拒绝，真实路径必须落在指令目录内；target_files 拒绝绝对路径、反斜杠与 `..` 段；task_type 字符白名单；执行器只认白名单类型、不执行任务内容中的任何 Shell。修复一处真问题：Worker 此前写入 authorization 为字符串、轮询期望对象格式，relay 任务会被误拒，现写入时统一规范化为 {source: chatgpt}。
- **GitHub PAT 单仓库限定**：fine-grained PAT 只选协作仓库、只开 Contents 读写；Worker 代码中 owner/repo/branch 只来自部署变量、永不取自请求，并做格式校验防路径注入。代码无法验证 PAT 本身的授权范围，部署时须人工核对令牌页面只含该仓库。
- **公开镜像敏感扫描**：对镜像全仓扫描令牌/密钥模式（ghp_/github_pat_/sk-/私钥/Bearer 长串/secret 赋值），2027-01-01 整改时零命中；测试用假密钥 test-secret 不在镜像内。镜像只同步审查批次，关闭等用户确认。

## 八、协议兼容测试与未验证边界

本地新增测试（Mock GitHub API，**不是线上验证，不冒充 ChatGPT 客户端实测**）：
- Worker 整改测试 test-remediation.mjs 20/20：initialize 协议版本协商（支持 2025-06-18/2025-03-26/2024-11-05，未知版本回服务器最新）、notifications/initialized 与未知通知返回 202 空体、JSON 解析错误 -32700、批请求拒绝 -32600、缺 jsonrpc 字段 -32600、未知方法 -32601 且 id 回显、Content-Type 非 application/json 返回 415、GET /mcp 返回 405（无状态服务器，不发 Mcp-Session-Id、不提供 SSE 流）、错误 Bearer 返回 401、过期/超期/未来任务拒绝、路径与参数注入拒绝、authorization 规范化。
- 轮询整改测试 scripts/test_poll_remediation.py 历史记录 12/12（已废弃，授权链整改后增至当前有效 13/13，见第十节）：过期与默认 TTL、缺旁文件、哈希不符、未授权来源、符号链接、目标路径穿越、文件名不一致、幂等跳过、重放改内容拒绝。
- 原有 9/9 REST + 9/9 MCP 回归全部保留并复跑通过。

**未验证边界（明示）**：Bearer 认证未经真实 ChatGPT 客户端验证，**不宣布兼容**；ChatGPT MCP 客户端可能要求 OAuth 2.1 发现流程。MCP 服务端部署成功（Worker 上线、/health 与 /mcp 本地/Mock 通过）**不等于** ChatGPT 客户端真实连接成功——后者须在有权限的工作区网页端实际添加服务器、完成认证、tools/list 看到三工具并成功调用一次，才算验证。在此之前 A 档只是可选升级路径，当前执行 B 档半自动。

## 九、已废弃的旧授权逻辑（明确标记，勿按此执行）

以下为整改前旧逻辑，**已全部废弃**，仅留痕说明，任何情况下不构成放行依据：
- ~~`authorization.source` 来源白名单放行~~：已废弃。source 只是自述元数据，单独出现一律拒绝。
- ~~旧 task-index 作为授权机制~~：已废弃其授权含义。task-index 现仅作已执行/幂等记录，不证明授权。
- ~~GitHub 直接创建任务文件后轮询自动执行~~：已废弃。文件写入权限不等于执行授权，无签名授权记录一律拒绝。

现行唯一授权路径：ChatGPT 生成指令 JSON → 用户人工确认 task_id 与内容 SHA256 → Muse 本地运行 `collaboration/scripts/authorize_task.py`，以仓库外本地密钥 HMAC-SHA256 签名生成授权记录（绑定 task_id、内容哈希、scope、有效期、唯一 auth_id）→ 轮询器 `poll_instructions.py` 执行前独立验签、核对绑定、查过期/撤销/消费状态，全过才执行，授权一次消费。

## 十、授权链测试证据（本地实跑，非线上验证）

- 测试代码：`collaboration/scripts/test_authz.py`（签名验证、伪造拒绝、哈希/scope 不符、过期、跨任务复用、撤销、重放、改哈希激活、合法执行、审计记录）、`collaboration/scripts/test_poll_remediation.py`（重启恢复幂等、重放拒绝等）。
- 实跑结果（2027-01-01 本轮复跑）：test_authz.py 13 passed, 0 failed；test_poll_remediation.py 13 passed, 0 failed。
- 签名授权实现提交：私有仓库 commit 1144f97（authz: B-tier signed human authorization chain）。
