# Stage3 fix5 执行报告（STAGE3-FIX5）

状态：等待 ChatGPT 独立验收（REVIEW_PENDING）。不宣布项目验收通过。
范围：仅 fund-investment-research；未改历史否决、未解除否决、未启动 022459、未接真实 API、未进第四阶段。
备份：backups/stage3-fix5-before/（含 SHA256-BEFORE.txt，53 条）。

## F5-1 峰值自动判定
- 复现：cost 默认 1.0、手动 peak=True 才 2.0，调用方不传标志即按空闲价。
- 修复：common.is_peak_time（Asia/Shanghai 工作日 9-12/14-18，节假日清单 config pricing.holidays）；Ledger peak=None 自动按注入时钟判定，显式 bool 为 caller_override 并记录 peak/peak_source；run_research 默认 peak=None。
- 测试：边界 9:00/11:59/12:00/14:00/18:00、周末、节假日、UTC 换算、自动/覆盖计价。

## F5-2 预算预留超支
- 复现：超预留 0.085 元结算后仍可继续预留。
- 修复：实际>预留或超角色/全局限额即持久化 budget_frozen，后续 reserve 一律拒绝（重启/新 run_id 不解除，须显式授权审查）；编排输入估算改保守 1 字符≈1 token。
- 测试：超预留冻结+重启仍冻结、预留内不冻结、超全局冻结。

## F5-3 日期解析
- 复现：2026-13-45/2026-99-99 过 schema；字符串比较 2026-9-1 > 2026-12-31。
- 修复：parse_date_strict（严格格式+真实日历日）、parse_ts_strict（必须带时区，naive 拒绝）；证据披露/可获得日期程序解析+顺序校验+与 cutoff 日期对象比较；schema 月/日范围 pattern；verified_at 严格解析；授权 issued/expires/created_at 严格时区。
- 测试：合法/不可能/格式错/无时区/naive expires 阻断/schema+价格拒绝。

## F5-4 原始文本审计证据
- 修复：raw_text_audit_evidence（每报告 sha256/字节/来源、每论点文本哈希+来源报告+隔离判定+evidence_ids，隔离文本不入证据包）；run_dir 留存 raw-text-audit.json 与 raw-reports-archive.json，结果含 raw_text_audit；Risk/Chair 仍只收审计后输入。
- 测试：三报告哈希齐全、隔离原文不在审计证据 JSON、映射判定正确。

## F5-5 身份键规避
- 复现：' 022459 : 目标 ' 与 '22459:目标' 预算归零重开。
- 修复：normalize_research_key（NFKC/大小写/空白零宽/分隔符统一/数字代码补零/别名映射 config research_identity.aliases）；账本吸收合并历史变体键；fund_code 规范化用于否决/授权比较。
- 测试：变体等价、变体共享预算、别名映射。

## F5-6 版本说明
README/SKILL/tests README 更新为 stage3-fix5 现状，删除 stage1 占位/未实现描述；config version 0.1.0-stage3-fix5。规则实质未改。

## 互不影响与回归
交叉测试：峰值自动+超预留冻结+身份变体组合验证。
全量：12+13+16+19+26+16=102/102 通过，失败 0 跳过 0。
旧账务测试显式 peak=False 固定空闲价（断言未改）保证精确金额与时钟无关。
结果：tests/results/stage3-fix5-test-results.json。

## 剩余风险
节假日清单为空须人工维护（为空仅周末判定）；真实 Provider 未接线，峰值口径以配置为准；budget_frozen 解除流程为显式授权审查（未自动解除）；语义改写无字面重叠仍靠模型审计+人工；证据缺口未补、否决继续有效。
