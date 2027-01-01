# FUND-RESEARCH-V01 统一判断补充整改 002 报告

日期：2027-01-02。未调用真实 API、费用 ¥0、未启动 022459、未部署、未清理旧版。断点续跑保留（专项 6/6）。

## 1. 用户出口 final_report-only（内部/最终严格隔离）
- `run_research` 返回结构分离：顶层仅非判断编排元数据（run_id/fund_code/status/deliverable）+ `user_result` + `internal_archive`。
- 用户最终接口 = `user_result = {status, deliverable, final_report}`；`extract_user_result()` 为 final_report-only 出口函数；用户文件 `final-report.json`（仅 final_report 本体）与 `user-result.json`。阻断时 `final_report=None`，不交付任何方向/行动。
- 原始 `decision`（含内部兼容枚举 `decision_state`）、角色意见、审计/账本/门禁/否决记录只保留在 `internal_archive` 与内部归档 `run-result.json`/checkpoint，供审计追溯；不再有顶层兼容 `decision` 字段向用户暴露。`build_final_report` 白名单字段且不含 `decision_state`。
- `validate_user_result_isolation()` 递归扫描用户出口：出现 decision/decision_state/bull/bear/rebuttal/audit/risk/chair/role_opinions/internal_archive 等内部或竞争键、或 final_report 非白名单字段集，即报错；编排交付前强制校验。现有测试改为读 `internal_archive`，断言意图不变。

## 2. Schema/门禁白名单防绕过 + 自由文本竞争结论扫描
- `schemas/decision.schema.json`：`additionalProperties:false`（顶层与 change_conditions 项），新增必填字段（见第 4 节），decisive/key_risks 非空字符串与唯一性收紧。
- 程序门禁同口径白名单（`ALLOWED_DECISION_FIELDS`）：未列字段一律阻断，不靠黑名单；嵌套结构只允许 `change_conditions` 的 indicator/source/horizon 非空字符串，其余嵌套/多值/对象型文本一律阻断；`decisive_evidence_ids` 必须存在于本次证据索引（门禁新增 `--evidence-ids`，编排自动传入；`check_gate(..., known_evidence_ids=...)`）。
- 自由文本可解释规则（SKILL.md 同步）：严格字段 core_conclusion/confidence_basis/risk_response/strongest_counterargument_response/evidence_weighting/key_risks 中，断言的方向/行动标签（中英文，含加仓/减仓）与唯一所选不一致、或多标签并列（看多+看空、加仓+减仓）、或竞争标记（备选/方案A/二选一/另一方案/请用户选择/「或者+方向行动标签」）一律阻断。
- 防误伤：否定表述（不看多也不看空、不得加仓）不算断言；单个条件反转分支（若跌破则转空）不算当前竞争判断，多个条件分支并列才阻断；`change_conditions` 内方向/行动标签作为反转本身允许（备选/方案A 仍阻断）；正常风险表述（规模下降或者经理变更）通过。专项含正反例。

## 3. 真实角色分歧离线专项（完整编排 stub）
新增 `tests/test_unified_judgment_002.py` 13/13，其中完整六角色编排场景：
- 六角色严重分歧（Bull 强烈看多/Bear 强烈看空/反驳互不让步）→ 唯一 NEUTRAL+HOLD_OBSERVE final_report，角色原文不进用户出口、内部归档保留 decision。
- 多空证据接近 → 唯一 NEUTRAL+DEFER_DECISION。
- Audit 隔离关键数据不可靠的核心论点 C1，Chair 只用存活证据 S1 → 唯一 final_report；全部核心论点被隔离 → BLOCKED、Risk/Chair 未调用、无 final_report。
- Risk 否决（见第 5 节）；证据不足（无 claims）→ BLOCKED、无 final_report、Risk/Chair 未调用。

## 4. Chair 综合推理专项验证
- 新增必填字段 `strongest_counterargument_response`（回应反方最强论据）与 `evidence_weighting`（解释证据权重），进 schema、final_report、chair 提示词与 SKILL 规则。
- 门禁校验：非空、两者必须引用至少一个决定性证据编号、决定性编号必须存在于证据索引、evidence_weighting 须含权重/决定性/可靠性/时效/强度等权重说明、全部文本不得以投票/多数/表决/票数/平均置信/概率平均/意见平均等作为依据（否定提及如「非投票决定」允许）。

## 5. Risk 否决正向通过
- 门禁直测与完整编排双验证：否决有效时 NEUTRAL+DEFER_DECISION 正向通过门禁并完成交付（唯一 final_report）；Chair 试图 ADD_RESEARCH 覆盖否决被阻断。

## 6. 唯一方向/行动与隔离验证
- final_report 方向/行动均为单值字符串、白名单字段集精确匹配；用户出口递归扫描无 decision/角色意见字段；磁盘 `final-report.json` 与内存 final_report 一致，内部 `run-result.json` 保留 decision/decision_state 兼容枚举。

## 测试（离线 stub，全部 exit=0）
- Stage3 103/103（pressure 12+1 E2E、fix 13、fix2 16、fix3 19、fix4 26、fix5 16）。
- 安全 7/7（supplement003）、攻击回归 9/9（supplement002）、集成 3/3、离线 4D 2/2、断点续跑 6/6、统一判断 6/6 + 新增专项 002 13/13。
- 夹具更新：9 个测试文件 Chair 夹具补新必填字段、决定性证据改为索引内 B1、内部字段改读 internal_archive；断言意图不变。测试运行产生的 results 易变 json 已恢复实施前版本，不进清单/patch。

## 备份、清单、哈希
- 实施前备份 `backup-pre-unified002-20270102.tar.gz` SHA256 `e6ba8e63f9a5bc468acadf9d66916072d1407a0be55393e348eee83f74b08a7c`（报告目录内，含 backup.sha256）。回滚：解包覆盖正式目录；账本/否决/审计/run 存档不清零。
- 新清单 `MANIFEST-UNIFIED-002.sha256` 53 项静态文件（排除 backups/、__pycache__、tests/results 与 supplement 易变结果 json、清单自身），`sha256sum -c` 全 OK；副本在报告目录 `MANIFEST.sha256` 与 `MANIFEST-UNIFIED-002.sha256`，正式目录同步一份。旧清单保留不覆盖。
- patch `unified-002.patch` 18 个文件（SKILL/README/chair 提示词/decision schema/common/gate_check/run_research/9 个夹具/统一测试/新专项/新清单）。
- 关键哈希：SKILL.md `b84d08de…3fb5`、prompts/chair.md `a20dea1f…e9d8`、schemas/decision.schema.json `7991d186…0ebc`、scripts/common.py `d9215ab2…1e55`、scripts/gate_check.py `aab71776…1085`、scripts/run_research.py `c21d9305…dda6`、tests/test_unified_judgment_002.py `5bed8d7c…113d1`。

## 过度设计提示
- 未新增服务/依赖/部署；自由文本扫描为可解释规则集而非 NLP 模型，存在同义改写绕过与极端表述误伤的残余风险，靠独立审计兜底，不宜继续堆词表做成伪语义系统。
- Chair 推理质量（是否真综合而非机械投票）程序只能校验字段/引用/投票表述缺席，不能系统级强制；已在 SKILL 明示。
- 升级前旧格式 Chair 断点（缺新必填字段/决定性证据不在索引）恢复时会被门禁阻断，需重跑 Chair，不静默放行。

## 并发文件提示（需父级核对）
- 实施期间正式目录出现非本任务文件 `stage3-fix-code-snapshot-detail.md`，且 `backups/stage3-fix5-before/docs/stage3-fix-code-full.md` 被并发修改；前者被本任务误判为测试残留删除、全工作区未找到副本，后者未触碰且已排除出 patch/清单。若系并行文档任务产物，需其重建 snapshot-detail 并核对 backups 改动归属。
