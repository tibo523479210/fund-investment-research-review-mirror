# FUND-RESEARCH-CLEANUP-001 整理报告
日期: 2027-01-02

## 盘点总量
- 正式 Skill custom-skills/fund-investment-research: 1.4M (清理前1.7M)
- 审计服务 fund-research-audit: 56K
- 历史批次报告目录: 26个, 合计1.3M
- collab私有仓14M + 公开镜像仓6.4M (Git历史, 保留)
- goals目录128K (保留)

## 分类
- A正式运行(保留原地): Skill全部代码/提示词/配置/统一判断003/断点/审计门禁/MANIFEST; 审计服务+systemd+健康检查
- B重要历史(归档保留): 26个批次报告目录 -> fund-research-archive/batches/ (含INDEX.txt); collab双仓; 历史MANIFEST; tests/results
- C可清理(已清): __pycache__/*.pyc 约300K
- D不确定(未动): docs/stage3-fix5-code-full.md 哈希与RECONCILED清单不符(并行文档编辑漂移), 未回滚未删除

## 动作
1. 26个批次目录从workspace根目录移入 fund-research-archive/batches/, 根目录只剩正式Skill(在custom-skills)、审计、归档、collab、goals
2. 删除全部__pycache__
3. 发现审计服务inactive(systemd单元丢失, 疑VM重启/etc不保留): 已用install-autostart.sh恢复, active+enabled, 健康检查healthy
4. 未删任何历史报告/备份/否决/审计记录; GitHub镜像仓未动(历史证据)

## 验证
- MANIFEST-RECONCILED-001: 69/70 OK, 1项文档漂移(docs/stage3-fix5-code-full.md, 非代码)
- test_unified_judgment_003: 5/5 PASS (服务恢复后; 服务停时门禁正确BLOCKED)
- 审计健康: healthy, 403认证强制
- 费用¥0, 未调API, 未启动022459

## 说明
项目总量本就很小(正式+历史约3M), 清理价值在根目录整洁与可追溯, 不在空间。collab双仓20M为Git历史证据, 不建议删。
