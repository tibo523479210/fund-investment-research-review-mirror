# FUND-RESEARCH-V01 审计服务开机自启 + 状态门禁报告

日期：2027-01-02。未调用真实 API、费用 ¥0、未启动 022459、未新增付费基础设施、未改变研究逻辑（六角色/统一判断/预算不变）。

## 实施前缺口（如实）
- 审计服务靠手动 `start-audit.sh` 拉起，机器重启后不会自动恢复。
- 正式研究入口 `run_research` 此前不探活审计服务，服务停了也能跑（可绕过审计门禁）。

## 1. 开机自启
- systemd 单元 `fund-research-audit.service` 已安装到 `/etc/systemd/system/` 并 `systemctl enable`（实测 `is-enabled=enabled`，`multi-user.target.wants` 符号链接存在），`WantedBy=multi-user.target`，机器重启随 multi-user 目标自动启动。
- `Restart=on-failure` + `RestartSec=3`：进程崩溃自动拉起。
- 旧手动进程（pid 3527）已停，改由 systemd 接管（实测 `is-active=active`，监听 127.0.0.1:18443 仅回环）。
- 单元源文件与重装脚本保留在持久区 `~/workspace/fund-research-audit/systemd/`（`fund-research-audit.service` + `install-autostart.sh`）：VM 整体替换后 `/etc` 不保留，跑一次 install 脚本即可恢复自启。此为如实边界，不声称替换后自动存在。

## 2. 启动失败日志
- 标准输出追加 `~/workspace/fund-research-audit/service.log`，标准错误追加 `service-error.log`；每次启动尝试先写带时间戳一行（`audit service starting (pid …)`）。
- 实测重复启动（端口占用）：退出码 1，`OSError: [Errno 98] Address already in use` 完整堆栈写入 service-error.log。

## 3. 启动状态检查
- 新增 `scripts/audit_health.py`：无凭证 `GET /anchor` 探活，健康服务返回 403 `unknown client`（认证强制、不消耗 nonce、不写状态）；连接拒绝/超时/异常响应一律判不健康。CLI 输出一行 JSON，健康 exit 0、不健康 exit 1。
- 新增 `~/workspace/fund-research-audit/check-audit.sh`：systemd active/enabled + 健康探活一并报告。

## 4. 审计门禁（不能绕过）
- `run_research` 正式流程最前面（否决预检与任何模型调用之前）探活审计服务；不健康直接 `BLOCKED`、零模型调用、无 final_report，原因写入内部归档 `blocked_reason` 与 stage_log `0_audit_service_gate`。
- 配置 `config/defaults.yaml` 新增 `audit_service: {required: true, host: 127.0.0.1, port: 18443, timeout_seconds: 2}`；**删除该节不能绕过**（缺省即 required）；只有显式 `required: false` 才关闭，属可见、可审计的配置变更，关闭时 stage_log 明记 DISABLED。
- 实测：`systemctl stop` 后 check exit=1，正式入口 mock 运行返回 `BLOCKED, deliverable=False, final_report=None, model_calls=0`；`systemctl start` 后健康恢复 exit=0。

## 5. 重启测试
- `systemctl restart`：恢复 active，探活健康。
- 崩溃模拟 `kill -9` 主进程（pid 5234）：systemd 自动拉起新进程（pid 5250），探活健康。
- 停服→启动：健康状态正确翻转（见上）。
- **如实限制：未做整机重启实测**（在运行中的云机内无法自行重启整机验证）；开机自启依据是 enabled + multi-user.target.wants 符号链接 + restart/崩溃恢复实测。整机重启后首次使用前建议跑一次 check-audit.sh 确认。

## 6. 测试与回归（离线 stub，全部 exit=0）
- 新增专项 `tests/test_audit_gate.py` **5/5**：死端口探活不健康、缺配置仍 required、服务停 BLOCKED 零调用、真实审计服务起时门禁放行且研究完成（6 调用）、显式 required=false 才关闭。
- 全量回归：Stage3 口径全过（pressure 12/12+ E2E、fix 13/13、fix2 16/16、fix3 19/19、fix4 26/26、fix5 OK）、安全 9/9+7/7、集成 3/3、离线 4D 2/2、断点续跑 6/6、统一判断 6/6、002 13/13、003 接口隔离 5/5。
- 新清单 `MANIFEST-AUTOSTART-001.sha256` 59 项校验 59/59 OK（SHA256 `afc223fa…b4a0`）；旧清单保留。
- 关键哈希：audit_health.py `3a27c595…555`、run_research.py `710a3d6e…a01c`、defaults.yaml `707cdfc1…603`、test_audit_gate.py `f1c4118b…872d3`、SKILL.md `4b94a12a…466`、autostart.patch `da3c182d…6fa`。
- 实施前备份 `backup-pre-autostart-20270102.tar.gz` SHA256 `05999ca4…55e`；回滚：解包覆盖 skill 目录 + `systemctl disable --now fund-research-audit.service` 并恢复手动 start-audit.sh；账本/否决/审计数据不清零。
- 附带披露：实施期间正式目录出现并发文件 `stage3-fix2-code-full-verbatim-detail.md`（非本任务产物，未触碰、未纳入清单与 patch）；tests/results 易变产物未纳入 patch。

## 当前状态
审计服务由 systemd 管理：active + enabled，127.0.0.1:18443 健康；正式研究带审计门禁。022459 未启动，首次真实研究仍须单独下令。
