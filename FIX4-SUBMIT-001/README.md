# Fund Investment Research V0.1

版本：0.1.0-stage1（2027-01-01，第一阶段：目录结构与基础定义）
权威规则：SKILL.md（唯一权威，其他文件引用不复制）

## 模块职责
- config/ 参数化配置（模型、预算、价格、期限），禁止写死在代码
- prompts/ Bull、Bear、反驳、主席、风险官、审计角色提示词（本阶段占位与职责定义）
- scripts/ 编排、门禁、审计、账单（本阶段占位说明，逻辑在后续阶段实现）
- schemas/ 证据、否决状态机、四选一决策 JSON Schema
- references/ 数据来源清单与中国基金研究要点（只写方法，不写项目结论）
- tests/ 十项验收测试清单与 fixtures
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
- 0.1.0-stage1 2027-01-01：第一阶段部署，创建目录结构、SKILL.md、基础配置与 schema。编排逻辑未实现，等待下一阶段授权。
