# Fund Investment Research V0.1

版本：0.1.0-stage3-fix5（第三阶段程序编排与门禁已实现并经 fix1-fix5 修复；真实 provider 未接线，证据待补，否决有效）
权威规则：SKILL.md（唯一权威，其他文件引用不复制）

## 模块职责
- config/ 参数化配置（模型、预算、价格、期限），禁止写死在代码
- prompts/ Bull、Bear、反驳、主席、风险官、审计角色提示词（参数化，盲开局隔离）
- scripts/ 九阶段编排、独立门禁、审计隔离、持久化预算账本（已实现，Mock 验证；真实 provider 后续阶段）
- schemas/ 证据、否决状态机、四选一决策 JSON Schema
- references/ 数据来源清单与中国基金研究要点（只写方法，不写项目结论）
- tests/ 原始12项 + fix1-fix5 回归测试与结果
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
