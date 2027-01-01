# AUDIT-MANIFEST-RECONCILIATION-001 审计部署清单完整性修复报告

执行时间：2027-01-01T21:51:51Z（清单生成时刻）
边界遵守：未替换/未重新部署正式版；未修改研究逻辑、统一判断003、断点续跑、审计门禁、systemd 配置；未停止/重启审计服务（全程 enabled + active 只读确认）；未调用真实模型 API，费用 ¥0；未启动 022459；未删除/覆盖历史备份与历史审计记录；历史清单原样保留。

## 1. 新清单

- 文件：`~/workspace/custom-skills/fund-investment-research/MANIFEST-RECONCILED-001.sha256`
- 清单自身 SHA256：`7c39dd995dcae1ae33b6ede5ccc3c94f8e80b0323e7ec3914eb9988c18be4f77`
- 条目：70 项 = 原 MANIFEST-AUTOSTART-001 的 59 项（哈希刷新至当前文件）+ 此前未入清单的 7 个文件 + 4 个审计部署脚本。
- 路径口径：相对 `~/workspace/`，以便同一清单覆盖 Skill 目录与审计目录。验证命令：`cd ~/workspace && sha256sum -c custom-skills/fund-investment-research/MANIFEST-RECONCILED-001.sha256`
- 生成后立即复验：**70/70 全部 OK**。
- 排除项（与既有清单口径一致）：各 MANIFEST*.sha256 本身、`tests/results/` 易变产物、`__pycache__/`。

## 2. 补入的 4 个审计部署脚本（此前未入任何 Skill MANIFEST）

| 文件 | SHA256 |
|---|---|
| `fund-research-audit/systemd/fund-research-audit.service` | `41e2734892ff2ca0f35d12b564f3d02bb4508308efd25ba91fe2ddfa45c5bdcf` |
| `fund-research-audit/systemd/install-autostart.sh` | `451937c1c47d5f2a342d7c64e645d67848da40c713451a9a6e5d16f6cbe105af` |
| `fund-research-audit/check-audit.sh` | `ae1b95780210f2c5f4a1afbedfe05bf59891e07d63e7a053fe07e087a57dbeac` |
| `fund-research-audit/start-audit.sh` | `adba2359e4355832d266f302a35aca8fcde7d309fedfa642b4e9f93106cc523b` |

systemd 单元源文件与已安装副本 `/etc/systemd/system/fund-research-audit.service` 哈希完全一致（`41e27348…bdcf`）；`systemctl is-enabled` = enabled，`is-active` = active。

## 3. 文档差异处理（如实）

MANIFEST-AUTOSTART-001（59 项）本次复验 54/59 OK，5 项 FAILED，均为自启动报告之后并行文档任务的编辑，非代码/配置漂移：

| 文件 | 当前 SHA256 |
|---|---|
| `SKILL.md` | `d8c058c71cd9af3cc84db64a0631deac3d77ca7f0568c17c7cc964154075e33e` |
| `docs/stage3-fix2-code-full.md` | `c10e4a630662484b5aac1661870c8bff5374441c326d1bf80ff626e81d72f13d` |
| `docs/stage3-fix3-code-full.md` | `155337022c7291164113a910bae785aed927edcbd6bbd4fe830a87926b8863f6` |
| `docs/stage3-fix4-code-full.md` | `57b90fce7fc9b30577521ebab12792ae08f112452f26f944d2c4161e80b61d62` |
| `stage3-fix4-code-snapshot-detail.md` | `c519f3fc6072c638bc1c83b99c6003a82651d22d283fc06166aeb6edade59131` |

另有 7 个文件此前不在 AUTOSTART 清单中（并行文档任务新增的 verbatim 快照 5 份 + 2 份 supplement 测试结果 JSON），本次一并纳入新清单：`stage3-fix-code-full-verbatim-detail.md`（`0112e001…0680`）、`stage3-fix2-code-full-verbatim-detail.md`（`569992c3…8b6c`）、`stage3-fix3-code-full-verbatim-detail.md`（`c5ebe58d…72e74b`）、`stage3-fix4-code-full-verbatim-detail.md`（`70a3b314…d96`）、`stage3-fix5-code-full-verbatim-detail.md`（`ee3494bd…fcb`）、`tests/test-supplement002-results.json`、`tests/test-supplement003-results.json`。

处理方式：不回滚、不覆盖任何文档；新清单以当前文件哈希为准，旧清单保留作历史证据。注意：并行文档任务若继续编辑，文档条目哈希还会漂移，届时需再刷新清单；代码与配置条目不受影响。

## 4. 代码/配置未漂移证据

以下关键条目与 MANIFEST-AUTOSTART-001 记录一致，本次未改动：

- `scripts/run_research.py`（含审计门禁）：`710a3d6e1f004cb0be75a84ca5bc7929f0799ad4cd366ca7efe6b3d6649ea01c`
- `scripts/audit_health.py`：`3a27c595c9056cdb6bea179d95f168517fd27924498efbb978f2f2d20e897555`
- `config/defaults.yaml`：`707cdfc13e0f6da80183762026031823d87e1a94be48436dbe922895ff697603`

## 5. 结论

云端正式运行版本不变（统一判断003 + 断点续跑 + 自启动整改合并版）；交付文件现已完整入清单、可追溯：70/70 校验通过，4 个审计部署脚本与全部文档差异均已纳入。无需替换正式版本。等待 ChatGPT 独立验收。
