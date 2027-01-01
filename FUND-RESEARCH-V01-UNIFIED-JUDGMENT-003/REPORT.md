# FUND-RESEARCH-V01 UNIFIED-JUDGMENT-003 最后验收整改报告

日期：2027-01-02。未调用真实 API、费用 ¥0、未启动 022459、未部署云端、未删除旧版、未扩大预算。断点续跑保留。

## 1. 正式用户接口只返回 user_result
- 原编排实现改名为内部 `_run_research_internal`（仅程序内部与回归测试断言用，不得作为用户接口，SKILL.md 已明示）。
- 正式入口 `run_research(**kwargs)` 只返回 `user_result={status, deliverable, final_report}` 本身；返回对象不含 `internal_archive`、顶层编排元数据或任何内部字段。返回前再跑 `validate_user_result_isolation`，违规抛错不交付。
- 内部完整结果（原始 decision/decision_state、六角色相关记录、审计、账本、门禁、否决记录、stage_log、request_capture）单独原子写入内部归档文件 `internal-archive.json`：有 run_dir 时写 run_dir 内；无 run_dir 时写 veto 状态文件旁 `internal-archive-<run_id>/internal-archive.json`，不再只存在于返回值。完成、门禁阻断、BLOCKED 三条路径均写内部归档；`run-result.json`/`user-result.json`/`final-report.json` 兼容保留。
- 旧回归测试改 import `_run_research_internal as run_research` 保留原断言意图（它们断言内部归档内容）；正式接口由新增专项直测，不靠旧测试证明隔离。

## 2. 接口专项测试（新增 tests/test_unified_judgment_003.py，5/5）
直接调用正式入口 `run_research`（离线 stub）：
1. 完成路径：返回键集恰为 {status, deliverable, final_report}，递归键扫描无 internal_archive/decision/decision_state/bull/bear/rebuttal/audit/risk/chair/role_opinions/ledger/gate_verdict/veto_record 等，序列化文本无角色原文泄漏。
2. 内部完整结果只在 `internal-archive.json`（含 decision/ledger/gate_verdict），`user-result.json` 与返回值逐字一致。
3. 无 run_dir：返回仍隔离，内部归档文件仍落盘（veto 旁 internal-archive-<run_id>/）。
4. Risk 否决：公开入口只得 NEUTRAL+DEFER_DECISION 唯一 final_report。
5. 门禁阻断（竞争字段）：BLOCKED、final_report=None、返回无内部字段，阻断详情只在内部归档。

## 3. stage3-fix-code-snapshot-detail.md 恢复核对（如实披露）
- 当前文件存在：302 行 / 18,097 B，SHA256 `f3918bd0a017b36e73fed5a41bbb54b24988c6064113b8b407553f9cacb33fa2`，已被 SKILL.md/README Detail Files 引用，本次纳入清单。
- 只读调查全部来源：更早全部 tar 备份（candidate/checkpoint/unified001/unified002 实施前备份）、私有仓与公开镜像 Git 全历史、全部 MANIFEST——均无此文件、无其哈希记录；全工作区仅此一份。文件 birth 晚于 002 清单，判定为 002 误删后由并行文档任务重建的新文件。
- **无法证明当前内容与被删版一致，也不存在更早历史原始版可比；被删版哈希无任何记录，缺失内容不可恢复、未伪造。**当前重建版保留使用，其自述为 backups 快照的逐文件 detail 并指向 docs/ 逐字快照。

## 4. backups/stage3-fix5-before 并发修改核对与恢复
- 确认原始备份内容曾被改变：原始记录哈希 `0112e001f887937f300ddc9b68e0c5a191bd2bee8b4324c75e79958430280680`（1,603 行/85,277 B，备份自身 MANIFEST.sha256 与 SHA256-BEFORE.txt 一致、未被改）；并发版为 98 行摘要，哈希 `e8ae2af9…a9174`，该备份当时过不了自身校验。差异为有意摘要化改写（自称 summary 并指向原文），非损坏。
- 逐字原文完整保留于正式 `docs/stage3-fix-code-full.md`（哈希 0112e001…），本次已据此恢复 `backups/stage3-fix5-before/docs/stage3-fix-code-full.md` 至原始哈希，并补回缺失的空 `runs/.gitkeep`（空文件哈希与清单一致）；恢复后该备份 `sha256sum -c MANIFEST.sha256` 全 OK（0 失败）。
- 附带发现（未触碰、仅披露）：`backups/stage3-fix2-before/docs/stage3-fix-code-full.md` 同样已被摘要化改写（137 行，哈希 1733ff04…b8e，其清单记录同为 0112e001…），不在本次指令范围，未恢复，待独立验收裁定。

## 5. SKILL.md/README 部署状态旧描述修正
- SKILL.md 版本行更新为含 002/003；状态行删除「生产部署未获准/单次硬顶未验证/max_tokens 未验证/解冻待定」旧描述，改为实际状态：个人自用生产就绪验收已通过（A1 max_tokens 实证、A2 真实 4D 一致、B5 程序瑕疵补记备案）、B3/B4-c 按个人自用威胁模型降可选、已部署个人云端运行（审计 127.0.0.1:18443、重启手动拉起）、003 待独立验收、022459 未启动须单独授权、首次真实研究等用户下令。
- README.md 同步版本/状态/变更记录。SKILL 统一判断节同步 003 接口口径。

## 6. 全量回归（离线 stub，全部 exit=0）
- Stage3 103/103（pressure 12+1 E2E、fix 13、fix2 16、fix3 19、fix4 26、fix5 16）。
- 安全 7/7、攻击回归 9/9、集成 3/3、离线 4D 2/2、断点续跑 6/6、统一判断 6/6、002 专项 13/13、003 接口专项 5/5。
- 测试产生的 results 易变 json 已恢复实施前版本，不进清单/patch。

## 备份、清单、哈希
- 实施前备份 `backup-pre-unified003-20270102.tar.gz` SHA256 `8c3c6e0521fe97cdc3e536ac2e9d0bdef4fff2e3b8f7142d23f562d113550ce6`。回滚：解包覆盖正式目录；账本/否决/审计/run 存档不清零。注意回滚会把 backups/stage3-fix5-before 快照带回摘要版，如需保留原始备份恢复，覆盖后按第 4 节再恢复一次。
- 清单 `MANIFEST-UNIFIED-003.sha256`：002 的 53 项更新哈希 + snapshot-detail + 003 专项 = 55 项，`sha256sum -c` 55/55 OK；旧清单保留不覆盖。
- patch `unified-003.patch`（SKILL/README/run_research/9 个测试 import/新专项/新清单；backups 原文恢复为整文件替换、不进 patch，以哈希证明）。
- 关键哈希：SKILL.md `251723d2…8673`、README.md `ff8dc881…8c06`、scripts/run_research.py `0d71bef8…cca7`、tests/test_unified_judgment_003.py `6507212d…d004`、stage3-fix-code-snapshot-detail.md `f3918bd0…fa2`、MANIFEST-UNIFIED-003 `db5fd2e9…bd01`。

## 残余限制
- `_run_research_internal` 仍可被同进程代码 import（Python 无真权限隔离），隔离靠正式入口口径+规则+专项测试，不称系统级强制；真强隔离需独立进程/用户权限，个人自用不扩大架构。
- 异常中断（StageFailure/强杀）路径不写 internal-archive.json，靠 checkpoint/run-status 断点存档恢复；完成与阻断路径均已落盘。
- snapshot-detail 被删版不可恢复（第 3 节）；fix2-before 备份摘要化未恢复（第 4 节），均待验收裁定。
