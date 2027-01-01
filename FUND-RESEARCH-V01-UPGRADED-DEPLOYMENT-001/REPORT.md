# FUND-RESEARCH-V01 升级版正式云端替换部署报告

日期：2027-01-02。授权：ChatGPT 最终验收通过后用户正式授权替换。实际费用 ¥0（未调用真实 API），未启动 022459，未新增付费基础设施，未扩大预算。

## 运行版本标识
- 正式版：`~/workspace/custom-skills/fund-investment-research/`，V0.1 + 断点续跑补丁 + 统一最终判断 003。
- 部署清单 `MANIFEST-DEPLOYED-20270102.sha256`（57 项，校验 57/57 OK），清单自身 SHA256 `a1e36d3d…b4d2`。
- SKILL.md SHA256 `1e37b19c…61f7`（状态行已更新为 003 验收通过、升级版正式替换部署）；scripts/run_research.py `0d71bef8…cca7`。
- 部署前核对：MANIFEST-UNIFIED-003 54/55 OK，唯一不一致为 README.md——并发文档任务新增 stage3-fix3 快照索引行（非代码改动）；部署期间另出现 stage3-fix4 快照文档，均已纳入部署清单。代码文件与验收版一致。

## 备份与回滚
- 替换前完整备份（正式目录+审计目录，287 文件，SHA256 `bf08cd0f…7dd`）存于 VM 临时区并校验；验证全部通过后按「不长期保留旧版副本」删除。
- 如实说明：该临时备份不在云端之外（本环境无云外存储通道）；旧版可从私有仓历史备份 tar 与各批次 patch 恢复（私有仓含 pre-checkpoint/pre-unified 系列备份）。
- 回滚方案：停审计服务→从私有仓备份解包覆盖正式目录→校验对应 MANIFEST→重启审计服务→离线冒烟。账本/否决/审计记录不清零。

## 服务替换
- 旧审计服务进程已失效（旧 pid 不存在、端口无响应），确认停止状态后以升级版 scripts/audit_service.py 重启：pid 3527，监听 127.0.0.1:18443 仅回环，HTTP 响应正常（未签名路径返回 not found，符合签名认证设计）。重启后仍须手动拉起（start-audit.sh），无自启。

## 验证结果（离线 stub，全部 exit=0）
- Stage3：pressure MANDATORY 12/12、fix 13/13、fix2 16/16、fix3 19/19、fix4 26/26、fix5 16 tests OK（合计 103 口径）。
- 安全补充 002 9/9、003 7/7；集成 3/3；离线 4D 2/2。
- 断点续跑 6/6（角色完成存档、Audit 前中断恢复、跳过已完成、重复恢复零调用、UNKNOWN 须确认）。
- 统一判断 6/6、002 分歧/综合专项 13/13、003 接口隔离 5/5（正式入口只返回 user_result，递归扫描无六角色/decision/账本/internal_archive；Risk 否决 NEUTRAL+DEFER 正向通过）。
- 预算硬停配置核对：config/defaults.yaml total_per_run=1.0、hard_stop_on_exceed=true，未改动。
- 清理后复测：003 5/5、断点 6/6、部署清单 57/57、审计服务仍运行。

## 资源清理结果
已删除旧版副本与无用资源：
- `fund-research-candidate-v01/`（旧候选整合版及旧备份 tar，约 4.0M）
- `fund-research-checkpoint-candidate/`（断点候选版，约 1.3M）
- 正式目录内 `backups/`（stage3 系列旧备份，约 1.4M；其完整性已于上一批次修复并校验，记录在私有仓/报告中）
- 各报告目录内 pre-checkpoint/pre-unified001/002/003 备份 tar、审计演练备份 tar、__pycache__、临时替换备份。
保留：升级版正式目录、审计服务目录（数据/密钥/身份）、各批次报告与清单（证据记录，旧版代码副本已不在其中）、历史 MANIFEST 文件（哈希追溯）。
云端运行版本只剩升级版一份。

## 限制
- 非流式半截生成文字仍不可恢复，只保已完成角色；UNKNOWN 确认重调可能重复计费，靠 held 核账+¥1 硬停兜底。
- 审计服务重启须手动拉起；root 可重写本地审计链（个人自用威胁模型已接受，GitHub 单锚可检出）。
- 首次真实基金研究与 022459 仍须用户单独下令。
