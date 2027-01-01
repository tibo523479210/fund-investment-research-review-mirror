# FUND-RESEARCH-V01 正式云端部署包与启动健康检查

日期：2027-01-02（Asia/Shanghai）
状态：个人自用生产就绪验收通过（008）；用户已授权部署启动与健康检查。
范围：六人基金研究与投资决策 Skill（个人自用）；不启动 022459，不开展真实基金研究（首次真实研究须用户另行下令）。

## 1. 部署构成（现有资源，新增费用 ¥0）

| 组件 | 位置 | 说明 |
|---|---|---|
| Skill 正式版（冻结） | `~/workspace/custom-skills/fund-investment-research/` | V0.1，不再修改已验收代码 |
| 审计服务数据/密钥 | `~/workspace/fund-research-audit/` | 目录 0700，writer/reader/admin 种子各 0600，identities 只存公钥 |
| 审计服务进程 | 127.0.0.1:18443（仅回环） | 非回环明文被代码拒绝；对外须 mTLS（可选增强 B4-c，非阻断） |
| 模型连接 | 连接器 `custom.deepseek` | API Key 存于安全连接器，文件/日志/命令中无密钥；模型 `deepseek-flash` |
| 外部锚定 | GitHub 公开镜像单锚 | 每次研究运行后 + 每周锚定审计根哈希（B4-b） |
| 回滚备份 | 合并前备份 tar（SHA256 `801bc804…db1b`）、候选包、冻结快照 | 见 §5 |

## 2. 配置清单（核对结果）

- `config/defaults.yaml`：模型 `deepseek-flash`，连接器引用 `custom.deepseek`（只存引用名，无凭证）。
- 预算硬停：`budget_cny.total_per_run = 1.0`，角色分账 bull/bear/rebuttal 各 ¥0.20、audit ¥0.15、risk ¥0.10、chair ¥0.15，不挪用；`hard_stop_on_exceed: true`，重试计入原任务，拆 run_id 不重置。
- 价格表：闲时输入 ¥1/输出 ¥4 每百万 token，峰时 ×2，`verified_at: 2027-01-01`，有效期 90 天，过期拒绝调用须复核。
- 边界：`read_only: true`，不连券商、不执行交易、不生成交易指令。
- 残余费用风险（B3 裁定）：无服务商单次绝对硬顶；单请求数学上界约 ¥0.04 依赖 max_tokens 服务端执行（A1 已实证），任务级 ¥1 账本硬停后续请求，不声称绝对保证。

## 3. 启动步骤

1. 核对冻结版哈希：`cd ~/workspace/custom-skills/fund-investment-research && sha256sum -c MANIFEST.sha256`（预期见 §6 注）。
2. 启动审计服务：`~/workspace/fund-research-audit/start-audit.sh`（已在运行则跳过；重启后不自动拉起，须手动启动）。
3. 检查 API 连接（只读、零费用）：`python3 ~/workspace/custom-connectors/custom.deepseek/bin/chat.py balance`。
4. 首次真实研究前：确认证据包、截止日、预算账本为新 research_key，价格表未过期；用户下令后才运行六角色流程。
5. 运行后：审计锚定记录同步 GitHub 镜像；费用账本与结论归档。

## 4. 本次启动健康检查结果（2027-01-02 实测）

- 审计服务：**运行中**，pid 3346，监听 127.0.0.1:18443（仅回环），启动日志正常。
- 密钥权限：审计目录 0700，三角色种子 0600。✔
- API 连接：`balance` 只读检查成功，`is_available: true`，余额 ¥8.01；密钥经安全连接器注入，未出现在文件/日志。✔（本次检查零费用）
- 预算配置：任务级 ¥1 硬停与角色分账如 §2，`hard_stop_on_exceed: true`。✔
- 冻结版哈希：SKILL.md `136791ba…110d`、MANIFEST `d4240218…01f0` 与冻结记录一致；MANIFEST 58 项中 **54 项 OK，4 项不一致**——均为 `tests/results/*.json` 测试结果文件（回归重跑产物），代码/配置/提示词文件全部一致。部署包不依赖结果 JSON；如需恢复原样，从冻结备份还原该 4 文件即可，不改代码。
- 未执行：真实模型调用、真实基金研究、022459——均不在本次授权内。

## 5. 回滚方案

1. 停审计服务：按 `service.pid` 结束进程；审计账本与锚定记录保留不删。
2. Skill 回滚：解包合并前备份覆盖正式目录（先验 SHA256 `801bc804…db1b`），或切回候选包；冻结快照与历史报告不动。
3. 预算冻结不清零、历史否决不解除；回滚不重置账本。
4. 连接器回滚：断开 `custom.deepseek` 即切断模型调用（fail-closed，无密钥残留于文件）。

## 6. 部署后首次运行验证清单（首次真实研究时逐项核对）

- [ ] 证据包哈希与截止日记录，关键证据五项标注齐全，缺口标 UNKNOWN/DEFER 不伪造
- [ ] Bull/Bear 盲开局隔离，Rebuttal 回应最强反方，Audit 隔离清单，Risk 否决状态，Chair 唯一主结论（四枚举之一）
- [ ] 账本逐请求预留/结算，累计 ≤¥1，角色分账未超，失败/截断如实记录
- [ ] 审计链 verify 通过，运行后 GitHub 单锚锚定
- [ ] 结论披露数据缺口影响；研究状态非交易指令
- [ ] 费用实际扣减与账本对账并向用户报备（调用 DeepSeek V4 须报备）

## 7. 剩余事项

- 镜像同步：本包暂存本地，同步私有仓/公开镜像需用户确认放行 git 提交推送（沿用此前流程）。
- 可选增强（非阻断）：B4-c 独立 WORM/mTLS、审计服务开机自启。
- 022459 与首次真实研究：等待用户另行下令。
