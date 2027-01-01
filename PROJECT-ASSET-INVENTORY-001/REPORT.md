# PROJECT-ASSET-INVENTORY-001 项目总资产盘点与原始路线图恢复

日期：2027-01-02。性质：只读盘点。未修改代码、未调用模型、未产生费用、未启动 4D/022459、未解除冻结、未改历史否决。

## 一句话结论

最初设计是一个四阶段工程：Stage1 规则与结构 → Stage2 六角色提示词参数化 → Stage3 程序编排与门禁（Mock 验证）→ Stage4 真实环境验证（4a 模型冒烟、4b 真实数据干跑、4c 六角色真实协作、4d 重复性）。前三阶段已完成并验收；Stage4 完成 4a、4b 部分通过关闭、4c 合成协作完成但生产安全整改冻结；4d 未启动；真实基金（022459）正式研究从未启动。当前交付物是「机制已验证、生产未获准」的冻结归档，不是可直接用于正式投资决策的生产系统。

## 1. 最初设计：多少阶段、多少功能

### 1.1 工程阶段（4 大阶段，Stage4 再分 4 小步）

| 阶段 | 原定目标 | 验收方式 |
|---|---|---|
| Stage1 | 技能结构与规则：SKILL.md 唯一权威规则、十条继承机制、五条限制、九阶段流程、四选一枚举、否决状态管理、预算/失败规则、目录骨架（config/prompts/scripts/schemas/references/tests/runs） | 文档审查 |
| Stage2 | 四角色（Bull/Bear/Risk/Chair）提示词移植参数化 + Rebuttal/Audit 接口模块；config/defaults.yaml 参数化（模型、价格、六角色预算、四选一枚举、路径模板） | 提示词审查、权限隔离 grep 检查 |
| Stage3 | 程序实现：九阶段编排、独立门禁、审计隔离、持久化预算账本、否决状态机、输入隔离哈希；全部 Mock 验证 | 压力/回归测试（原始+fix1–fix5） |
| Stage4 | 真实环境验证，分四小步独立验收：4a 模型冒烟、4b 数据干跑、4c 六角色全流程单轮、4d 重复性 | 每步独立报告+ChatGPT 独立验收+用户批准才进下一步 |

Stage4 原始验收矩阵见 STAGE4-PLAN-REVISE-001 §6；后经辩论机制（STAGE4-DEBATE-MECHANISM-001）、预算拆分（STAGE4-PLAN-FINAL-FIX-001）、成本守卫（COST-GUARD-001/002）修订：4c 与 4d 各自独立最高 ¥1、分别记账不互补；交叉辩论 ≤2 轮、逻辑调用 ≤13、每逻辑实际请求 ≤4（最坏 52 次）；审计关键证据未过只能 DEFER_DECISION；Risk 否决不可覆盖。

### 1.2 研究流程功能（九阶段模块）

1. 数据采集与来源追溯；2. 证据质量评级；3. Bull 独立研究；4. Bear 独立研究；5. 多空交叉反驳；6. 主席综合与争议归纳；7. 证据引用审计；8. 风险官否决与决策门禁；9. 研究归档与历史版本管理。
实际调用链：1→2→3∥4（盲开局）→5→7（审计隔离坏论点）→8 裁决写入（主席只读）→6 主席综合→8 独立门禁→9 归档。

### 1.3 核心机制功能清单

- 六角色：Bull/Bear/Rebuttal/Audit/Risk/Chair，盲开局输入由脚本组装隔离（哈希留痕），不靠模型自觉。
- 证据体系：可追溯编号、统计期/披露日/获取日/修订状态/缺失估算标记五项、审计四级检查（存在性/可追溯性/支持性/时效性）、坏论点隔离主席不可恢复。
- 决策：四选一机器枚举 ADD_RESEARCH/REDUCE_RESEARCH/HOLD_OBSERVE/DEFER_DECISION，研究状态非交易指令；禁多数投票；Bear 最强反证完整保留；判断改变条件须量化指标+来源+期限。
- 否决：独立持久化、唯一编号、只追加哈希链、主席只读、解除须独立重审授权（authorizer≠reviewer、过期/单次使用校验）、文件故障默认阻断。
- 预算：单次完整任务 ¥1 硬上限、六角色分预算不挪用（0.20/0.20/0.20/0.15/0.10/0.15）、调用前原子预留、重试/重启/拆 run_id 不重置、held/orphaned 挂账、价格过期拒绝调用、截断判失败。
- 边界：不交易、不连券商、不生成买卖指令；022459 前三轮否决继续有效、技能无权清除；项目数据不进技能目录；与旧技能（vibe-trading/trader-*/akshare 等）独立并行。
- 协作基础设施（后加，非 Skill 本体）：ChatGPT↔Muse B 档半自动交接（任务包入仓、HMAC 人工授权、白名单执行、公开镜像复核）、Cloudflare relay 方案（未部署）。

## 2. 资产盘点（实物在哪）

### 2.1 Skill 本体 `~/workspace/custom-skills/fund-investment-research/`
- SKILL.md（唯一权威规则，V0.1 stage3-fix5）、README.md、MANIFEST.sha256
- config/defaults.yaml；prompts/ 六角色；schemas/ 三份（decision/evidence/state）
- scripts/ 七个程序（run_research 编排、gate_check 门禁、audit_citations 审计、isolation 隔离、ledger 账本、veto_state 否决、common 公共；约 1456 行）
- references/ 三份（china-fund-notes、data-sources、evidence-gaps）
- tests/ 六个测试文件（约 1852 行）+ results/ 六份结果 JSON；docs/ Stage2/3 及 fix1–fix5 报告与代码全文；runs/（空，仅 .gitkeep——从未产生正式 run）；backups/ 六代修改前备份（stage3-before 及 fix1–fix5-before）

### 2.2 私有协作仓 `~/workspace/collab/fund-investment-research-collab/`
collaboration/ 下 protocol/state/inbox/outbox/relay/scripts/reviews/archive/evidence；evidence/ 共 25 个批次目录（B 档交接、DOC 对账、Stage3 终审、4a/4b/4c 全链、冻结与状态索引）。另有根目录若干 Stage4 方案目录。既有未提交改动 `collaboration/state/audit-log` 长期未触碰。

### 2.3 公开镜像仓（fund-investment-research-review-mirror）
35 个批次目录：从 FIX4/FIX5 提交、relay、B-VERIFY、B-IMPLEMENT、DOC-RECONCILE、STAGE3 终审三件、STAGE4 方案五件、4a 提案与报告、4b 六件、4c 十一件（提案→执行→整改 001/002/003→补充 001/002/003→最终包→冻结→状态索引）。每批 REPORT.md+MANIFEST.sha256，固定 commit Raw 链接交付。

### 2.4 项目数据与目标
- `~/workspace/finance/bull-bear/archive-v0.1/`：022459 前置研究归档（ACCEPTANCE-ARCHIVE、EVIDENCE-GAPS 七项缺口、RE-REVIEW-TRIGGERS、CHANGELOG-BACKUP）
- `~/workspace/goals/fund-investment-research-v0-1/`：目标定义 + Stage3 终审证据副本
- 持仓数据在 finance/ 下，与本 Skill 分离（按设计不进技能目录）

## 3. 哪些真正完成（已验收）

| 项 | 状态 | 证据 |
|---|---|---|
| Stage1 结构与规则 | 完成 | SKILL.md/README 变更记录 |
| Stage2 提示词参数化 | 完成 | docs/stage2-report.md |
| Stage3 程序+Mock 测试 | 验收通过（用户 2027-01-02 确认） | 103/103（13+13+16+19+26+16；README 旧口径 102 已对账，差 1 为原始批 E2E） |
| B 档半自动交接 | 完成，模拟 7/7 | B-IMPLEMENT-001 |
| 4a 模型冒烟 | 验收通过 | Flash 1 请求、费用 ¥0.000137、stub 8/8 |
| 4b 数据干跑 | 部分通过并关闭冻结（非全面通过） | 110020 净值 728 行、六类资产对账差额 0.00、穿透覆盖约 21% |
| 4c 合成六角色协作 | 机制完成（HOLD_OBSERVE、费用 ¥0.176、九 stub 全过）；生产安全整改冻结归档 | FINAL-PACKAGE + FROZEN-001 + STATUS-INDEX-001 |

## 4. 代码完成但没有集成

1. **4c 预算门禁整改代码**（SUPPLEMENT-003/code/ 五文件：audit_service、budget_guard、common、ledger、per_request_caller）：逐请求预留结算、字节上界 token 估算、Ed25519 双签解冻、独立审计服务、受信配置、硬顶证据门禁、保留字段防护——全部只在独立整改目录，未合并进 Stage3 正式技能（合并须另行审查授权+全量回归）。正式技能 scripts/ledger.py 仍是 Stage3 版（含 4c 执行时暴露的聚合结算缺陷路径）。
2. **真实 Caller**：4c 执行用的真实 DeepSeek 调用层是一次性注入编排器的，未沉淀为技能内正式模块；技能 config 仍指向 connector 引用、无生产调用入口。
3. **数据采集层**：4b 验证了易方达官方净值/定期报告链路，但采集脚本与标准化产物只在证据批次/私有仓，未做成技能内可复用的数据管线模块；references/data-sources.md 仍是方法清单。
4. **Cloudflare relay Worker**：代码与 Mock 测试完成（REST/MCP 各 9/9），从未部署，OpenAPI 为占位 URL；实际协作走 B 档人工中继。
5. **审计服务生产形态**：mTLS/WORM/独立主机只有接口与部署方案，同机进程实测，未实际部署。

## 5. 仍然缺失

### 5.1 生产阻断（4c 冻结五项，未解决）
真实服务商单次费用硬顶证据；独立审计主机+TLS/mTLS+WORM 实际部署；max_tokens 服务端强制验证；人工解冻合规性裁定；Stage3 合并+全量回归授权。无硬顶证据时生产模式拒绝真实请求——即当前架构诚实结论为无法保证单次绝对 ≤¥1。

### 5.2 数据层缺口（4b 遗留）
510310 2026Q1 报告缺失；ETF 穿透覆盖约 21% 非完整穿透；沪深300 指数日序列未获许可、基准日度独立复算未通过；易方达数据非独立双源；历史版本不可证明、不得严格 Point-in-Time 回测；长期存储授权未确认、不得进生产数据链；中证估值免费自动化未核实。

### 5.3 研究层缺口
- 022459 七项证据缺口（A500 成分盈利、长历史 PE/PB、全收益指数、资金序列与持有人结构、跟踪超额归因、B1/B5 原始来源）均未补齐，前三轮否决有效。
- 真实基金全流程研究从未运行（runs/ 为空）；同模型六角色非独立事实核查，异源审计未做；语义审计真实质量、结论稳定性均未验证。
- SKILL.md/README 状态行仍写「等待独立验收、第四阶段未授权」，与实际进度（Stage3 已通过、4a 通过、4b/4c 冻结）不一致——文档对账只做到 Stage3 时点，后续状态只记在证据批次，未回写技能本体（按冻结纪律未改，属已知文档滞后）。

## 6. 4D 原定要完成什么

原定：**重复性验证**。同标的、同研究截止日、同一证据包版本（哈希一致）独立完整重跑第二轮六角色全流程，与 4c 逐项对比：decision_state、六角色初始与辩论后意见、核心论点重合/新增/消失（重合率量化）、审计隔离清单、Risk 状态、未解决分歧；差异逐条解释（模型随机性/证据差异/审计差异），不要求结论相同，要求差异可解释，不一致如实报告不挑好听的一轮。预算：独立最高 ¥1、独立账本，与 4c 分别记账不互补（合计 ¥2 只是两任务上限之和）；不得以 4d 名义重跑 4c 未完成环节。交付稳定性对比报告后停等最终验收；4c 通过前不碰 022459，022459 正式研究须单独授权。

注意与现状的落差：4c 实际执行用的是合成包 SYN-FUND-001 而非真实基金，且生产安全未通过、代码未合并。因此即使启动 4d，也只能先回答「合成包重复性」或须先完成合并与生产阻断解除，再谈真实标的重复性——原路线图默认 4c 是真实全流程单轮，这一步实际被降格为合成机制验证，是路线图与执行之间最大的偏差。

## 7. 最终完整交付需要哪些文件

### 7.1 Skill 本体（生产版）
- SKILL.md（状态行更新至最终版）、README.md（变更记录补全 Stage4）、MANIFEST.sha256
- config/defaults.yaml（价格/模型/预算复核后版本）
- prompts/ 六角色最终版；schemas/ 三份
- scripts/：Stage3 七模块 + 合并后的预算门禁（逐请求预留、受信配置、硬顶证据）+ 正式真实 Caller + 数据采集/标准化管线 + 审计客户端；审计服务独立部署包（audit_service + mTLS/WORM 部署配置）
- references/：data-sources（授权核查结论版）、china-fund-notes、evidence-gaps
- tests/：Stage3 全量回归 + 整改专项/攻击测试合并版 + 4d 对比测试；results/ 结果 JSON
- docs/：各阶段报告归档；runs/ 正式研究运行目录（证据包、六角色原始输入输出、账本、审计隔离清单、Risk 裁决、Chair 报告、门禁判定、哈希清单）

### 7.2 验收与治理文件
- 每阶段 REPORT.md + MANIFEST.sha256（已有至 4c 冻结；缺 4d 提案/执行/对比报告、最终验收报告）
- 生产部署条件核销记录：硬顶证据材料、审计主机部署记录、max_tokens 验证记录、人工解冻裁定、合并审查记录
- 数据授权核查表最终版、数据源血缘表、历史版本管理记录
- 回滚方案与备份（已有各代 backups/，最终版须再做一份并验证恢复）

### 7.3 若进入 022459 正式研究（单独授权后）
七项证据缺口补齐材料、否决状态文件（只读导入历史+新裁决追加）、证据索引、正式研究报告（四选一状态+解除暂缓证据清单或方向性结论依据）。

## 8. 路线图恢复：剩余路径（仅列示，不启动）

1. 裁定人工解冻合规性 → 2. 整改代码合并 Stage3 + 全量回归 → 3. 生产阻断逐项核销（硬顶证据/审计部署/max_tokens 验证）→ 4. 数据层授权与双源问题定版（或接受降级口径）→ 5. 4d 重复性（先定合成还是真实标的）→ 6. 最终验收 → 7. 022459 证据缺口补齐后单独授权正式研究。每步仍须 ChatGPT 独立复核 + 用户明确授权。

停等用户与 ChatGPT 后续决定，不自行进入下一阶段。
