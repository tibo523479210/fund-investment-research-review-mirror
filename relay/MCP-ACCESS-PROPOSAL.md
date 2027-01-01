# ChatGPT 接入方式技术方案（2027-01-01 调研落地）

状态：待 ChatGPT 独立审查。双向闭环**尚未完成**，本文不宣布打通。
保留资产：现有 Cloudflare Worker、OpenAPI、部署配置、9/9 安全测试全部保留，未推倒重建。

## 一、逐项验证表（不可互相替代）

| 接入方式 | 当前可用性（2027-01-01） | 计划限制 | 能否在当前普通对话直接调用 | 写入能力 |
|---|---|---|---|---|
| Custom GPT + Actions (OpenAPI) | 已退役：个人 Free/Plus/Pro 不能新建 GPT | 存量 GPT 亦在停用 | 否（需另开 GPT） | 原可写，现不可新建 |
| 自定义 MCP Server（远程） | 正式支持，streamable HTTP | 全读写仅 Business/Enterprise/Edu；Pro 只读 fetch；Free/Go/Plus 帮助文档未列，定价页 Free 无 developer mode | 已连接时普通对话可调用；但 Free 连不上自定义服务器 | Business+ 可写，Pro 只读，Free 不可连 |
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
- 做法：升级/新建 ChatGPT Business 工作区（管理员开启 developer mode 与自定义 MCP 写权限），连接 `https://<worker>/mcp`，当前对话直接调 submit_instruction 下发、get_status/list_submissions 读结果；Muse 轮询执行回提交，ChatGPT 再读审查。
- 费用：Business 按席位月费（以官网现价为准，约每席每月数十美元量级，签约前核价）+ Cloudflare 免费。
- 权限：工作区管理员、MCP 写工具需管理员放行、GitHub PAT 最小权限不变。
- 风险：席位费用、管理员策略变更、OAuth 兼容性需实测（Bearer 是否被客户端接受，部署时验证，不行加 OAuth 前置）。

### B. 当前 Free 半自动（零费用，立即可用）
- 做法：ChatGPT 读公开镜像审查 → 输出完整指令 JSON（task 字段齐全）→ 用户一次粘贴：或发给 Muse 落仓库，或 GitHub 网页建文件到 instructions 目录 → Muse 轮询自动执行 → 新批次同步公开镜像 → ChatGPT 读审查。循环往复。
- 费用：零。权限：无新增。用户每轮只粘贴一次，不逐段复制代码报告。
- 风险：用户是中继点（不可消除，Free 权限所限）；指令完整性靠 Worker/轮询校验与哈希兜底；公开镜像只放审查材料，敏感扫描后同步。

### C. OpenAI API Responses + MCP 独立智能体（非当前对话）
- 做法：用 API 建审查智能体，经 MCP 调本 Worker 读写；当前 ChatGPT 对话不参与，审查上下文需另行喂入。
- 费用：API 按 token 付费 + Key 管理。风险：密钥保管、审查质量与当前对话不一致、双份上下文维护。不推荐作为主通道，仅备选。

推荐：先用 B 立即跑通真实闭环（fix5 审查即第一轮），同时评估 A 的席位费用决定是否升级真自动。C 不做。

## 四、部署步骤（A/B 共用 Worker）
1. Cloudflare 免费账号，`wrangler deploy` 本目录 worker.js。
2. 填两个 secret：RELAY_SHARED_SECRET（自编长随机串）、GITHUB_TOKEN（fine-grained PAT，仅协作仓库 Contents 读写）。密钥不进仓库、不发 ChatGPT 对话。
3. B 档：无需连 ChatGPT，指令 JSON 经用户粘贴入仓库，轮询执行。
4. A 档：Business 工作区管理员开启自定义 MCP，填 Worker /mcp 地址与 Bearer 密钥，发无害测试指令验证写入。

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
