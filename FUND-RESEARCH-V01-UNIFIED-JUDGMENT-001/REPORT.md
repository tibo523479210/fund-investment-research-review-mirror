# FUND-RESEARCH-V01 统一最终判断升级报告

日期：2027-01-02。未调用真实 API、费用 ¥0、未启动 022459。断点续跑补丁保留并兼容（checkpoint 专项 6/6）。

## 实施
- 权威规则 `SKILL.md` 新增「统一最终判断（强制）」：六角色独立分析只供内部研究/质疑/验证/风险审查；Chair 综合有效证据推理形成唯一判断；禁投票/意见平均/概率平均/机械多数决；证据不足或重大风险无法排除时唯一中性+暂缓；内部意见仅审计追溯。
- `prompts/chair.md` 同步：统一最终报告结构化字段必填。
- 程序校验 `scripts/common.py:validate_unified_decision` + `scripts/gate_check.py` 门禁强制：
  - 唯一 `direction`（BULLISH/MILDLY_BULLISH/NEUTRAL/MILDLY_BEARISH/BEARISH，看多/偏多/中性/偏空/看空）与唯一 `action_tendency`（加仓研究/持有观察/减仓研究/暂缓决策），标签一致；
  - 竞争性字段（directions/action_tendencies/alternative_*/competing_judgments/final_judgments/scenarios）或多值方向一律阻断；
  - 必填核心结论、决定性证据编号、置信度及依据、主要风险、`risk_response`（Risk 意见/否决处理）、失效/反转条件；
  - 方向-行动一致（加仓只能看多/偏多、减仓只能看空/偏空、暂缓只能中性）；
  - Risk 否决有效时只能中性+暂缓决策，Chair 不能覆盖；
  - 旧四枚举 `decision_state` 保留兼容，必须与 `action_tendency` 相同，不再代替方向判断；旧格式（无统一字段）Chair 输出被门禁阻断。
- `schemas/decision.schema.json` 新增统一字段并设必填。
- `scripts/run_research.py` 结果新增 `final_report`（唯一方向/行动/核心结论/决定性证据/置信及依据/主要风险/Risk 处理/失效条件），不含 Bull/Bear 等内部意见；原 `decision` 保留兼容。断点存档/恢复逻辑未改，恢复的 Chair 断点同样过统一门禁。
- 测试夹具 Chair 输出更新为统一格式（8 个测试文件），断言不变。

## 测试（离线 stub，exit=0）
- 新增 `tests/test_unified_judgment.py` 6/6：有效统一通过、竞争判断阻断、旧格式阻断、否决绑定、方向-行动不一致阻断、暂缓须中性+必填字段。
- 全量回归：Stage3 103/103（pressure 12+1 E2E、fix 13、fix2 16、fix3 19、fix4 26、fix5 16）、安全 7/7、攻击回归 9/9、集成 3/3、离线 4D 2/2、断点续跑 6/6。

## 备份与回滚
- 实施前备份 `backup-pre-unified-20270102.tar.gz` SHA256 `5431b598…a159`。
- 回滚：解包覆盖正式目录；账本/否决/审计/run 存档不清零。
- 新清单 `MANIFEST-UNIFIED-001.sha256` 56 项校验全 OK；原冻结/断点清单保留不覆盖。
- 变更文件 16 个（见 unified.patch）：SKILL.md、prompts/chair.md、schemas/decision.schema.json、scripts/common.py、scripts/gate_check.py、scripts/run_research.py、8 个测试夹具、新增专项测试与新清单。
- 关键哈希：SKILL.md `35ae1aa7…1aa`、chair.md `b44c42c2…525`、common.py `4e0df00c…a13`、gate_check.py `498f2925…a12c`、run_research.py `0db1405d…c82c0`。

## 限制
- 程序只能校验结构单值/一致/必填与否决绑定；Chair 是否真经综合推理而非机械投票，靠提示词与独立审计，不能称系统级强制。
- 升级前已存档的旧格式 Chair 断点恢复时会被门禁阻断（需重跑 Chair），不静默放行。
