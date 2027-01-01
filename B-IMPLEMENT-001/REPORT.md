# B-IMPLEMENT-001 B档半自动交接优化与模拟验收报告

## 流程（用户只用两个聊天界面）
1. ChatGPT 输出一个任务包（单代码块 JSON：task_id/task_type/instructions/acceptance_criteria，可选 target_files/query）。
2. 用户把任务包粘贴给 Muse（操作1）。
3. Muse 自动：intake_task.py 解析、补字段、写私有仓 inbox、生成 SHA256 旁文件、登记状态、回一张确认卡（task_id+sha256+scope）。
4. 用户核对后回复确认卡（操作2，人工授权；ChatGPT 正文不构成授权）。
5. Muse 自动：authorize_task.py HMAC 签名授权（绑定 task_id+哈希+scope）→ poll_instructions.py 校验/原子消费/白名单执行 → 生成报告+SHA256 清单 → 提交私有仓 → 敏感扫描后同步公开镜像 → 回用户报告地址。
6. 用户把镜像地址粘给 ChatGPT 复核（操作3）。

用户操作共 3 次粘贴/确认；不碰 GitHub/Cloudflare 后台、命令行、哈希计算。

## 本轮新增
- collaboration/scripts/intake_task.py：统一任务包入口，重复 task_id 用 O_EXCL 拒绝永不覆盖，target_files 防穿越，authorization.source 仅元数据。

## 模拟测试（临时副本 /tmp/btest，未执行真实项目修改，2027-01-01）
任务包 B-SIM-001（harmless_report, query=handover_status），sha256=3f463b383caccface78f500f843c42f8834880b71649e24331f0e1886c8a78f2
1. 接收任务包：✅ 解析围栏 JSON，写入 inbox+旁文件，确认卡生成。
2. Muse 自行写私有仓：✅ 本地写入成功；私有仓/镜像 git ls-remote 与 push --dry-run 均通（写权限在）。
3. 授权前拒绝：✅ poll 返回 rejected_unauthorized（source 字段不授权）。
4. 授权后白名单执行：✅ HMAC 授权后 executed，报告+manifest 生成（manifest 哈希 0645a74f…）。
5. 自动回传：✅ 报告落 outbox/muse-to-chatgpt/execution-reports/，poll 正常路径自动 commit+push 私有仓（模拟中 push=False 避免污染真实仓）。
6. 公开镜像复核：✅ 本报告同步镜像 B-IMPLEMENT-001/ 供 ChatGPT 读；敏感扫描零命中后同步。
7. 重复提交拒绝：✅ intake 重复 task_id 报错拒绝；执行后重放 poll 返回 skipped_already_processed。

## 安全审计
保留：HMAC 授权签名、task_id+哈希绑定、原子消费（O_EXCL）、防重复（409等价的 O_EXCL+task-index）、白名单（仅 harmless_report 自动）、敏感扫描、审计日志。未降低门禁，未部署 Worker，未改全局规则。

## 障碍
- 非白名单 task_type 仍只到 REVIEW_PENDING 等用户批准路径，不自动执行（设计如此）。
- 镜像同步目前由 Muse 手工执行扫描+复制+push，无独立脚本（可后续自动化，非本轮范围）。
- Free 下用户 3 次中继不可消除（产品权限限制，见 CF-AUDIT-001）。

停止，等待 ChatGPT 独立验收。
