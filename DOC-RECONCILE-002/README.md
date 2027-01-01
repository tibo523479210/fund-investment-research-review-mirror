# Fund Investment Research V0.1

版本：0.1.0-stage3-fix5（第三阶段）
状态：第三阶段程序与 Mock 测试已完成，等待独立验收；尚未宣布第三阶段通过。
尚未验证：真实 Provider、真实数据获取、真实模型语义审计。
第四阶段尚未授权，不得启动；022459 正式研究不得启动。
权威规则：SKILL.md（唯一权威规则文件，本文件不复制详细规则）

## 第三阶段已实现模块
- config/ 参数化配置（模型、预算、价格、期限）
- prompts/ Bull、Bear、反驳、主席、风险官、审计角色提示词（参数化，盲开局隔离）
- scripts/ 九阶段编排（run_research.py）、独立门禁（gate_check.py）、审计隔离（audit_citations.py、isolation.py）、持久化预算账本（ledger.py）、否决状态（veto_state.py）、公共模块（common.py）；均为程序实现，Mock 验证
- schemas/ 证据、否决状态机、四选一决策 JSON Schema
- references/ 数据来源清单与中国基金研究要点
- tests/ 原始12项 + fix1-fix5 回归测试与结果（fix5 全量 12+13+16+19+26+16=102/102 通过，失败 0 跳过 0；fix3 批次曾 60/61、G 间歇失败，fix4 G 压力 100/100、全量 87/87）
- runs/ 每次研究独立目录（只追加不覆盖）

## 与旧技能边界
独立并行，不覆盖不删移旧技能；不调用 vibe-trading 本体、trader-*；项目数据与历史报告不进本目录。

## 备份与回滚
备份：复制整个 fund-investment-research 目录，按 MANIFEST.sha256 校验。
回滚顺序（硬性）：
1. 先停用新技能（不再触发调用，runs 数据保留不动）；
2. 验证旧技能正常运行（抽查 vibe-trading、akshare-data、quantstats-check 说明可读、命令可用）；
3. 等待人工确认后，才清理新技能目录（移回收站，不直接永久删除）。
未经人工确认不得执行第 3 步。

## 变更记录
- 0.1.0-stage1：第一阶段结构与规则。
- stage2：四角色提示词参数化。
- stage3 + fix1-fix4：编排/门禁/账本/隔离程序实现与压力测试。
- stage3-fix5：峰值自动判定、预留超支冻结、严格日期、原始文本审计证据、身份键规范化、版本说明修正。
- DOC-RECONCILE-001：统一 SKILL.md 与 README.md 的版本/阶段/验收状态描述。
- DOC-RECONCILE-002：恢复 Stage1、Stage2 历史变更记录及原始/后续测试数量准确记录（仅 README.md）。
