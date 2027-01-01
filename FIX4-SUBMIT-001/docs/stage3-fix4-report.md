# Fund Investment Research V0.1 第三阶段最终修复 fix4 报告

范围：仅 F1–F4 + G。未进第四阶段，未接真实模型 API，未启动 022459
正式研究，未解除任何历史否决，未生成交易指令，未改旧技能/全局规则/
历史否决记录。旧测试四文件与备份逐字节一致，断言未删未弱未跳。

## 备份与哈希

- 备份位置：`backups/stage3-fix4-before/`（scripts 四文件、prompts
  risk/chair、config、旧测试四文件、MANIFEST），含 `SHA256-BEFORE.txt`。
- 修改前 SHA256（节选，全表见备份）：run_research `827bb227…`、
  veto_state `caa2cc63…`、ledger `7083179e…`、audit_citations
  `348d2bad…`、risk.md `28150aa5…`、chair.md `a766352d…`、
  defaults.yaml `6cd3f7e5…`。
- 修改后 SHA256：run_research `398a5776…`、veto_state `ae09268d…`、
  ledger `d110e40a…`、audit_citations `ee495a6f…`、risk.md
  `c6629765…`、chair.md `9b0706a8…`、defaults.yaml `d89b5822…`
  （仅版本号 stage3-fix2→stage3-fix4）、test_stage3_fix4.py
  `42be2381…`。全量见更新后的 MANIFEST.sha256。

## F1 Risk/Chair 完整请求隔离

根因：fix3 只扫描 package_text；渲染后 prompt 存在未审计入口——
`input_veto_state` 参数注入了否决状态文件真实路径、`output_path`
注入真实运行目录；risk/chair 模板含原始开局/反驳占位符、配置文件名
与状态文件名表述。

修复：
- 参数去真实化：`input_veto_state`/`output_path` 改不透明标签，
  任何 prompt 不再含真实文件系统路径。
- risk/chair 模板重写：输入仅审计后数据包，删除原始开局/反驳入口、
  文件名、路径表述。
- `assert_full_request_isolated()` 扫描实际完整请求（渲染 prompt +
  package_text），在预算预留与调用器调用之前执行；阻断项：隔离论点
  原文、改写摘要（特征 token 重叠 ≥3 且 ≥50%）、真实状态/运行路径
  字面量、未替换占位符、文件系统路径、原始文件名、读文件指令。
  无法可靠隔离即 BLOCKED 且该角色不被调用。
- 捕获证据：MockCaller 记录 prompt/package/full_request；运行结果
  `request_capture` 记录 risk/chair 三段 SHA256、长度、扫描结论，
  测试 V1 与实际捕获文本哈希逐一对账。
- 边界：无 token 重叠的语义改写扫描识别不了，依赖模型审计+人工。

测试 V1–V5 全过（正常捕获干净、路径入口、改写嵌入、文件名/读文件
指令、未替换占位符均 BLOCKED 且 risk/chair 未调用）。

## F2 证据不足端到端阻断

根因：审计模块异常/结果不完整此前以 StageFailure 抛出，未形成
BLOCKED 终态记录。

修复：审计合并异常统一转 BLOCKED 证据不足（保留原因、审计空清单），
Risk/Chair 不调用、无正式决策。空 claims/无核心/全隔离/仅非核心
通过/核心引用无效证据沿 fix3 规则 BLOCKED。

测试 W1–W7 全过，逐项记录输入条件、最终状态、实际调用角色、
risk/chair 是否调用（均为否）、阻断原因，见结果 JSON。

## F3 Token 限制三状态

`provider_call_boundary` 明确三状态：`passed_to_caller`（显式/**kwargs
为 true，不支持为 false）、`forwarded_to_provider` 恒 `unverified`
（未接真实 wiring 不得声称已转发）、
`provider_server_enforcement_verified` 恒 `false`。
`call_layer_limit_effective` 保留兼容并明示不是服务端执行证据；
`mock_validation_boundary` 明示 Mock 只证明程序向调用器传参。
测试 X1–X3 三类调用器全过。

## F4 预算账本并发一致性

- 真独立进程 + Barrier 同步测试 Y1–Y5 全过：两进程不同角色费用、
  四进程同时预留（恰 2 成 2 拒、无超额）、三进程同时结算、旧实例
  立即读最新、异常退出预留 orphaned 挂账一致（占用保留、支出为零、
  显式释放后恢复）。
- 金额改整数微元（1 元=1,000,000 micro）累计，Decimal 计价，
  float 字段为同步镜像；旧账本自动回填 micro。预算规则未改。
- 检查项覆盖 total_spent/role_spent/entries/run_ids 唯一性/
  reservations 状态/预算上限/丢失重复覆盖。

## G 否决状态并发写入竞态（最高优先级）

根因：`append_decision` 写后 `load_state()` 校验在锁外执行，与并发
写者替换锚点竞态（fix3 回归 60/61、G 间歇失败）；且公开读取无锁，
可观察状态已替换、锚点未替换的中间态。

修复（scripts/veto_state.py）：
- 写后校验移入独占锁内（`_load_state_unlocked` + 尾记录哈希对账），
  initialize 同样锁内校验。
- 公开 `load_state` 持共享锁（LOCK_SH），写者持独占锁（LOCK_EX），
  读者不暴露中间态；锁内代码只用 unlocked 内部函数防自死锁。
- flock 有界等待 30 秒超时默认阻断；进程死亡 OS 释放 flock，无永久锁。
- 签名、历史记录、状态机、授权机制原样保留；原 G 测试未改。

测试 Z1–Z6 全过：双进程追加、四进程连续追加 20 条顺序完整、
并发读写 60 次零错误计数单调、写入中途死亡（状态/锚点不一致被检出
阻断且不挂死；杀持锁进程后追加成功）、状态/锚点篡改阻断、
**G 压力 100 轮 100/100 通过**（每轮结果逐轮记录在结果 JSON）。

## 全量回归（实际命令逐套运行）

| 套件 | 运行 | 通过 | 失败 | 错误 | 跳过 |
|---|---|---|---|---|---|
| test_pressure.py（原始12+e2e） | 13 | 13 | 0 | 0 | 0 |
| test_stage3_fix.py（A–M） | 13 | 13 | 0 | 0 | 0 |
| test_stage3_fix2.py（N/O/P/Q） | 16 | 16 | 0 | 0 | 0 |
| test_stage3_fix3.py（R/S/T/U） | 19 | 19 | 0 | 0 | 0 |
| test_stage3_fix4.py（V/W/X/Y/Z） | 26 | 26 | 0 | 0 | 0 |
| **合计** | **87** | **87** | **0** | **0** | **0** |

原 G 测试本轮通过；G 压力 100/100。无失败原因需报告。

## 第三阶段验收标准对照

- 已通过（程序+Mock 实测）：九阶段编排、盲开局隔离、完整请求隔离
  扫描、证据不足阻断、审计隔离、风险裁决先于主席、独立门禁默认
  阻断、否决追加哈希链+锚点+并发安全、预算持久化/预留/并发一致/
  微元累计、截断判失败、Schema 英文枚举、授权注册校验。
- 未通过：无（本轮范围内）。
- 未验证：真实 Provider 转发与服务端 token 上限执行、真实取数、
  真实模型语义审计质量——均属第四阶段接入后必验。
- 证据不足：022459 七项证据缺口未补，历史否决继续有效，
  不得正式决策（与机制验收分离）。

## 强制边界与剩余风险

- 程序自动保证：状态机、输入/完整请求隔离扫描、哈希与锚点校验、
  Schema、预算硬停与并发原子、截断失败、门禁、并发锁。
- Mock 模拟验证：调用器传参、角色流程、并发进程行为（本机文件锁）。
- 真实 Provider 未验证：forwarded_to_provider=unverified、
  provider_server_enforcement_verified=false。
- 依赖模型行为：语义审计、论证质量、无 token 重叠的改写识别。
- 人工监督：授权注册、锚点/注册表保管、挂账对账、价格复核、验收。
- 本地哈希链+文件锁不抵御有权同时篡改状态与校验记录者；writer/
  注册表为软件逻辑约束，非 OS 身份隔离、非双人认证。
- orphaned/held 预留需人工对账释放；价格到期拒绝调用。

停止于此，等待独立验收；不宣布第三阶段最终通过。
