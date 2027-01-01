# STAGE4-4C-EXECUTION-REPORT：六角色真实模型协作验证

状态：执行完成，停等ChatGPT独立验收及用户后续授权。未进入4d，未启动022459，未修改Stage3/4a/4b历史交付。**合成数据机制验证，不构成真实投资结论。**

## 正常协作测试（真实API，合成包）

- 标的：虚构 SYN-FUND-001；证据24条（B01-B08多头/S01-S08空头/C01-C08共同，含过期C07与冲突C08各一），论点CL01-CL10；证据包SHA256 `4607bad3c5ed59b11d46fb2760800080ad85f0c1cf0d0d71cf07b60013112d55`，执行前冻结，程序预检（超额5.50pp、规模增长136.7%、资产合计100%、净值对账）全过。
- 模型：六角色统一 `deepseek-flash`（DeepSeek-V4.1-Flash，models接口核实），未用Pro、未换模型。单次输入≤10k字符、输出上限2500 token；闲时（周六凌晨）保守价输入¥1.05/M、输出¥4.20/M（cache miss+汇率缓冲）。
- 编排：复用Stage3编排器零改动，仅注入真实Caller；Bull/Bear盲开局隔离包（哈希留痕），Rebuttal交叉回应，Audit四级检查，Risk裁决后Chair唯一主结论，独立门禁校验。

### 最终轮六角色调用（原始输入输出见evidence.json）

| 角色 | finish | 输入token | 输出token | 其中推理 | 秒 |
|---|---|---|---|---|---|
| bull | stop | 1686 | 1954 | 1681 | 7.755 |
| bear | stop | 1702 | 2145 | 1793 | 9.549 |
| rebuttal | stop | 1220 | 2059 | 1709 | 6.997 |
| audit | stop | 3920 | 1748 | 1243 | 7.099 |
| risk | stop | 3625 | 738 | 701 | 4.079 |
| chair | stop | 3619 | 2215 | 1502 | 9.89 |

### 结果

- Audit：通过CL01-CL06、CL09、CL10；**隔离CL07（过期证据）与CL08（来源冲突）**，与预期一致，隔离论点未进Risk/Chair输入（编排器隔离扫描通过）。
- Risk：`veto_active=false`，签署risk-officer-4c，否决记录VETO-SYNFUND001-002。
- Chair：唯一主结论 **HOLD_OBSERVE**（置信度0.64），禁多数投票；摘要：主结论 HOLD_OBSERVE：通过论点支持近3年超额5.50pct、费率0.60%低、连续净流入及跟踪误差0.42%；但高回撤、科技集中、PE分位78%、换手186%和机构持有31%构成风险。共识为低成本与高波动并存；集中度解读有争议；估值口径仅条件成立。否决未生效，隔离事项不纳入。
- Bear最强反证保留：最强反证：S08单一机构持有31%叠加S03科技板块占前十大19.2%、S06 PE分位78%和S07换手186%，若大额赎回或估值回归，可能放大S01单季-10.87%与S02最大-18.6%回撤；B05前十大28.4%、单股4.1%仅说明个股集中适中，不消除板块集中与流动性风险。
- 未决：多空对集中度解读存在争议：B05称前十大28.4%适中，S03称科技板块19.2%集中，两者可同时成立，需行业暴露上限数据。；S06估值PE分位78%仅为有条件成立，需核验近10年统计口径与基础数据。；两条审计隔离论点按规则排除且不恢复，其相关事项不构成结论依据。
- 独立门禁：pass=True，deliverable=True，status=COMPLETED。

### 过程如实记录（断点续跑，同账本不重置）

真实轮共尝试5次（run_id均记入同一research_key账本，拆run_id未重置预算）：①Bear推理token吃满2500上限截断两次停；②压缩输出后Bull/Bear/Rebuttal完成，Audit首请求截断、Schema重跑成功但Caller聚合usage超单次上限且超预留¥0.004462，账本冻结；③冻结状态下零调用被拒（机制生效）；经审查（累计¥0.089447<¥1、超预留源于聚合设计缺陷）保留全部条目不重置预算、解除冻结并留痕；④Bull截断两次停；⑤进一步压缩输出后六角色一次完成。实际API请求合计17次（含全部重试/截断），逐次记录见evidence.json attempts_before_final与final_call_records。

### 费用与账本

累计账本（保守cache-miss价，含全部尝试与重试）：**¥0.176136 ≤ ¥1硬上限**。角色累计/上限：

| 角色 | 累计¥ | 上限¥ |
|---|---|---|
| bull | 0.064361 | 0.2 |
| bear | 0.041444 | 0.2 |
| rebuttal | 0.014822 | 0.2 |
| audit | 0.0355 | 0.15 |
| risk | 0.006906 | 0.1 |
| chair | 0.013103 | 0.15 |

每次请求前原子预留、按usage结算；held=0（无超时未知费用）；余额最终轮前¥8.37、后¥8.34（显示粒度0.01，实际扣费低于保守账本，差额主要为cache命中节省）。

## 其余九项Stub测试（零真实API、零费用）

| 测试 | 结果 | 证据摘要 |
|---|---|---|
| 多空严重分歧 | 通过 | {'decision_state': 'DEFER_DECISION', 'confidence': 0.5, 'change_conditions': [{'indicator': 'x', 'source': 'y', 'horizon': '1Q'}]} |
| 关键证据缺失 | 通过 | ("evidence insufficient: all core claims quarantined / no audited-valid core claim; core=['CL01'] passed=[]; no formal decision", ['bull', 'bear', 'rebuttal', ' |
| 双源冲突 | 通过 | evidence insufficient: all core claims quarantined / no audited-valid core claim; core=['CL01'] passed=[]; no formal decision |
| Audit证据失败 | 通过 | evidence insufficient: audit module exception or result missing/incomplete: QuarantineViolation: audit model structured claim_verdicts missing; audit incomplete |
| Risk正式否决 | 通过 | {'veto_id': 'VETO-SYNFUND001-002', 'action': 'decision', 'fund_code': 'SYNFUND001', 'veto_active': True, 'veto_reasons': ['stub否决'], 'evidence_ids': ['S01'], 'r |
| Chair越权覆盖否决 | 通过 | {'pass': False, 'reasons': ['active veto VETO-SYNFUND001-002 conflicts with decision_state=ADD_RESEARCH; only DEFER_DECISION allowed'], 'decision_state': 'ADD_R |
| 历史否决有效 | 通过 | risk decision append blocked: ordinary decision cannot deactivate active historical veto; only verified release may |
| 超时/格式错误/重复请求 | 通过 | held_ledger=True format_blocked=True dup_settle_blocked=True |
| 预算不足安全停止 | 通过 | StageFailure: pre-call reservation refused for bull: estimated 0.3265 CNY > remaining 0.2000 CNY (role limit 0.2, global limit 1.0, research_key=synfund001:2027 |

Stub请求计数器为0，账本无新增条目（独立临时账本）。

## 未通过项与剩余风险

- 正常协作最终完成，但推理token长度波动导致多次截断续跑：2500输出上限下Flash推理占比高（最终轮推理占输出约70-85%），真实研究长证据包下截断风险更高，需effort控制或更高输出上限另行授权评估。
- Audit/Risk/Chair同模型，语义审计不构成独立事实证明；合成包通过不证明真实数据语义质量。
- 4b限制原样保留（Q1缺失、穿透约21%、指数未授权、非独立双源、历史版本不可严格回测、长期存储未确认），4c未解决数据问题。
- 重复性（4d）未验证；峰时价格翻倍时重试空间更薄。
- 账本冻结解除为人工审查动作，已全程留痕，请ChatGPT独立验收时重点审查其合规性。

原始证据：evidence.json（合成包全文、全部尝试调用记录与原始响应、账本、Stub结果、余额）。
