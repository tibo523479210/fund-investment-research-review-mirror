# FUND-RESEARCH-V01 最小断点续跑补丁 — 实施报告

状态：已实施到正式部署版，等待独立验收。未调用真实 API、费用 ¥0、未启动 022459、未新增付费基础设施、未扩大安全架构。

## 备份（实施前）
- `backup-pre-checkpoint-20270102.tar.gz` SHA256 `f98d1d18dfedf50bc5b5e297736a099e2503eef3adc5524652fb035977935535`（552K）
- 恢复验证：解包到 /tmp 与实施前正式版 `diff -qr` 无差异（RESTORE_DIFF_OK）
- 实施前：SKILL.md `136791ba…110d`、run_research.py `dc8f4c66…f923`、原 MANIFEST `d4240218…01f0`（原样保留不覆盖）

## 代码变更（仅 2 处 + 1 清单）
- `scripts/run_research.py` → `5131c347…aa05`（diff 见 checkpoint.patch `93f8b781…5de5`，210 行）
- 新增 `tests/test_checkpoint_resume.py` → `f03fd329…a84dc`
- 新增 `MANIFEST-CHECKPOINT-001.sha256`（55 项，基于修订部署清单 54 项更新 run_research 并加入新测试；易变 tests/results/*.json 仍不纳入）
- SKILL.md 未改，仍 `136791ba…110d`

## 机制
1. 每角色成功返回后立即原子存档 `checkpoint-<role>.json`（tmp+fsync+os.replace，含完整 response/usage/文本哈希/extra）；存档成功才有 COMPLETED 断点，存档失败标记 UNKNOWN 并中断，不假装完成。
2. 中断（异常/KeyboardInterrupt）写 `run-status.json`=INTERRUPTED，含 completed_roles、unknown_roles、role_states（COMPLETED/UNKNOWN/PENDING）。中断请求结果与计费未确认 = UNKNOWN，不假定成功。
3. 恢复：`resume_run_id` 沿用原 run_id/research_key；断点身份+状态+文本哈希校验通过才跳过已完成角色（零重复调用/计费）；篡改/损坏断点拒绝复用。
4. UNKNOWN 角色盲目重试被拒绝（零调用）；须显式 `resume_unknown_ack=True` 确认可能重复计费后才重调该角色。费用预留仍 held 挂账核账，不假装免费。
5. Risk 断点保存 veto_record，恢复不重复写否决记录；run-result/raw 归档/chair 文件原子写入；完成写 COMPLETED。
6. 原始角色输出、预算账本、审计记录保留原机制，未改。

## 测试证据（离线 stub，零 API 零费用，正式版副本全量运行）
- `test_checkpoint_resume.py` **6/6**：Chair 中断（5 断点+chair UNKNOWN）；UNKNOWN 无确认拒绝零调用；确认后恢复只重调 Chair、否决不重复、COMPLETED；篡改断点拒绝；重复恢复零调用；Audit 中断（bull/bear/rebuttal 存档、audit UNKNOWN，恢复跳过已完成）。
- 全量回归全部 exit=0：Stage3 103/103（pressure 13 含 E2E + fix13 + fix2 16 + fix3 19 + fix4 26 + fix5 16）、安全专项 7/7、攻击回归 9/9、集成 3/3、离线 4D 2/2、断点 6/6。
- 新清单校验 **55/55 OK**（exit=0）。
- 审计服务仍运行（pid 3346，127.0.0.1:18443 仅回环）；预算硬停配置未改（任务级 ¥1）。

## 回滚方案
1. 停用补丁：解包 `backup-pre-checkpoint-20270102.tar.gz` 覆盖 `~/workspace/custom-skills/fund-investment-research/`（或仅恢复其中 scripts/run_research.py 并删除 tests/test_checkpoint_resume.py 与 MANIFEST-CHECKPOINT-001.sha256）。
2. 账本、否决状态、审计日志、已有 run 存档不清零、不删除。
3. 回滚后按原修订部署清单校验 54/54，并重跑离线冒烟确认。

## 如实限制
- 非流式生成中的半截文字仍取不回（服务商不回传）；补丁只保已完成角色与 UNKNOWN 标记。保半截须改流式，未做（避免扩大架构）。
- UNKNOWN 确认重调可能与原请求重复计费，靠账本 held 核账与任务级 ¥1 硬停兜底，不声称零重复费用绝对保证。
- Risk 否决已写、断点 extra 未写之间的极窄窗口恢复可能重复否决，未消除。
- 传输超时仍由 Caller/连接器决定。
