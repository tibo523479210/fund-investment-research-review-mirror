# Fund Investment Research V0.1 正式合并与最终验收包（FINAL-ACCEPTANCE-PACKAGE-001）

范围：仅六人基金研究与投资决策子系统。边界：未调用真实模型 API、费用 ¥0、未部署生产、未启动 022459、未解除历史否决、冻结快照未覆盖。模拟/离线通过不报告为生产条件满足。

## 一、合并
- 基准：COMPLETION-PUSH-001 候选 `~/workspace/fund-research-candidate-v01/skill/`。
- 合并前完整备份正式技能：`backup-formal-pre-merge-20270102.tar.gz` SHA256 `801bc804…db1b`（与整合前备份一致）；合并前/候选逐文件哈希见本目录 hashes-formal-before.txt / hashes-candidate.txt。
- 候选已合并为正式版 `~/workspace/custom-skills/fund-investment-research/`；合并后与候选逐文件一致，仅 SKILL.md/README.md 版本状态行更新为正式版、新增离线 4D 测试。
- 正式版 MANIFEST.sha256 共 58 文件，`sha256sum -c` 全 OK。关键文件：SKILL.md `136791ba…10d`、ledger.py `4ac6cbe3…aa2`（与冻结一致）、budget_guard.py `c14ad27b…bc2`（冻结一致）、audit_service.py `adfa2f3c…de5e`（冻结一致）、per_request_caller.py `ab8f4761…104`（两处明示适配）、run_research.py `dc8f4c66…923`（managed-budget 修复）。
- 回滚：解包上述备份覆盖正式技能目录即恢复合并前版本；候选与冻结快照保留。

## 二、正式版完整回归（本轮实测）
| 测试 | 结果 |
|---|---|
| Stage3 全量 pressure13+fix13+fix2 16+fix3 19+fix4 26+fix5 16 | 103/103 |
| 安全专项 SUPPLEMENT-003 | 7/7 |
| 攻击回归 SUPPLEMENT-002 | 9/9 |
| 候选集成（单次计数/Schema重跑/生产拒绝/split-brain） | 3/3 |
| 离线 4D 重复性（新增） | 2/2 |
| 代码扫描 eval/exec/shell=True/pickle/verify=False | 无命中 |
| py_compile | OK |

复现：`cd ~/workspace/custom-skills/fund-investment-research && for t in tests/test_*.py; do python3 $t; done`（逐个运行，全部零 API 零费用）。

## 三、4D 离线重复性（可离线部分，已完成）
同合成证据包（哈希 bafc95a9…470）+ 确定性 stub，独立账本两轮结果完全一致：DEFER_DECISION、6 次实际请求、结算 ¥0.0036、门禁 0；审计判定扰动（pass→fail）被检出为分歧（deliverable=false、4 请求后停止）。
**未完成**：真实模型 4D 重跑（同证据包第二轮真实 Flash 对比）未执行，需另行授权与独立 ¥1 账本；离线结果不证明真实模型重复性。

## 四、生产阻断（逐项核实，未满足不伪报）
1. 真实服务商单次费用硬顶证据——未满足（待外部条件）；无证据生产拒绝真实请求，无法保证单次绝对 ≤¥1。
2. 独立审计主机+TLS/mTLS+WORM 实际部署——未满足（待外部条件）；代码/方案就绪，未部署。
3. max_tokens 服务端强制验证——未验证（需真实调用授权）。
4. 4c 人工解冻合规性——待 ChatGPT/用户裁定。
5. 数据层 4b 遗留（510310 Q1 缺失、穿透约21%、指数未授权、非独立双源、历史版本、长期存储）——未解决。
6. 同模型非独立事实核查——认知边界已明示。
合并授权项已由本轮指令满足并执行；其余阻断不因合并解除。

## 五、准确完工状态
六人基金研究子系统 V0.1：规则/提示词/编排门禁/预算安全整改已整合为正式 Skill 并全量回归通过；4a 通过、4b 部分通过、4c 合成机制完成、4D 离线重复性完成。**生产部署未获准、真实模型 4D 未执行、022459 未启动。** 待 ChatGPT 独立验收；后续需用户决定：真实 4D 授权、解冻裁定、生产前置条件取得。
