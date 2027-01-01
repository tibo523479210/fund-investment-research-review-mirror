# B-VERIFY-20270101-001 证据补充说明

性质：独立补充说明，只解释与关联现有记录。未重新执行任务、未重新生成授权、未修改原始任务/授权记录/历史日志。补充日期 2027-01-01。

## 一、状态一致性

- 原始任务 `task.json` 仍为 `PENDING`、`output_commit=null`、`sha256_manifest=null`：这是不可变任务设计。任务 JSON 是下发时的原始指令，内容哈希 `903005c72ee36956ca195addd244a1e1587eba09b69e3aa13675fc15a0b84acd` 在人工授权时被签名绑定；执行后回写 status/output_commit 会改变哈希、破坏授权绑定与完整性校验，因此原始任务永不回写。这两个 null 字段是下发时占位，执行结果不回填此文件。
- 独立最终状态记录：私有仓库 `collaboration/state/task-index.json` 中 `B-VERIFY-20270101-001` 条目，公开镜像对应 `B-VERIFY-20270101-001/status.json`（该条目的公开副本）。最终状态 `REVIEW_PENDING`，转换链 PENDING→RUNNING→TESTING→SUBMITTED→REVIEW_PENDING，均在 2027-01-01T20:03:57+08:00 记录。
- 关联证据：最终状态条目含 `content_sha256=903005c7…84acd`（与原始任务文件实测哈希一致）、`auth_id=AUTH-2C3E16CC96E842AE`、`output_files` 指向执行报告与清单。提交链：任务下发 commit `65ae4b6` → 执行结果 commit `168fd9f42209a07105f364152e9ada614478995e`（含报告、清单、授权记录、task-index、审计行）→ 重复拒绝证据 commit `ce6aa93` → 镜像 commit `4958df07bcb736e80464b84e6abf6d58ff362cd4`。

## 二、签名与授权

- 签名验证成功事件（现有审计原文）：`{"at": "2027-01-01T20:03:57+08:00", "event": "authorization_verified", "task_id": "B-VERIFY-20270101-001", "detail": "AUTH-2C3E16CC96E842AE"}`。该事件在轮询器 `verify_authorization()` 全部校验（HMAC 签名、task_id、内容哈希、scope=harmless_report、未过期、未撤销、未消费）通过后、执行前写入。
- 验证器版本与时间：验证代码为 `collaboration/scripts/authz.py` + `poll_instructions.py`，授权链引入 commit `1144f97`，执行时仓库状态 commit `168fd9f`；无独立版本号字段，如实以 commit 标识。验证时间 2027-01-01T20:03:57+08:00。授权记录：auth_id `AUTH-2C3E16CC96E842AE`，authorized_by=user，authorized_at=2027-01-01T12:03:53+00:00，expires_at=2027-01-04T12:03:53+00:00，scope=harmless_report。签名值与密钥不公开。
- 授权消费：原审计**没有**独立的 `authorization_consumed` 事件，如实说明，不伪造。消费机制是状态性的：执行时 auth_id 被写入 task-index 该任务条目；`verify_authorization()` 将 task-index 中已出现的 auth_id 视为已消费，再次使用返回 `authorization already consumed (replay denied)`。消费证据即 task-index 条目中的 `auth_id` 字段与下条重复拒绝记录。
- 重复执行拒绝记录（现有审计原文）：`{"at": "2027-01-01T20:04:09+08:00", "event": "rejected_already_processed", "task_id": "B-VERIFY-20270101-001", "detail": "REVIEW_PENDING"}`，复跑轮询返回 `skipped_already_processed`，未重复执行。

## 三、执行结果

- 如实说明：白名单无害执行器 `execute_harmless()` 只写模板化执行报告与清单，**没有实际查询系统状态**，原报告因此无查询结果数值。以下为从现有状态文件提取的真实值（提取非重新执行）：最终状态 REVIEW_PENDING；claimed=true；task_type=harmless_report；content_sha256=903005c7…84acd；auth_id=AUTH-2C3E16CC96E842AE；authorized_by=user；updated_at=2027-01-01T20:03:57+08:00；output_files 两项（报告+清单）。
- 轮询器与环境：`collaboration/scripts/poll_instructions.py`（授权链 commit `1144f97`），Python 3.12.3，Muse 云端 Linux，cron 每 8 分钟轮询。
- 报告生成路径：私有仓库 `collaboration/outbox/muse-to-chatgpt/execution-reports/B-VERIFY-20270101-001-EXECUTION-REPORT.md`；清单 `collaboration/outbox/muse-to-chatgpt/test-results/B-VERIFY-20270101-001-MANIFEST.sha256`。
- MANIFEST 与公开报告对应关系：MANIFEST 唯一一行记录私有仓库报告路径及其哈希 `38f0ad72…98f6`；公开镜像 `B-VERIFY-20270101-001/EXECUTION-REPORT.md` 与私有报告**同一文件内容**，实测哈希同为 `38f0ad728e04e5cf649f5b256bc49a25c243ebcffe934f16fc551aa1485b98f6`；镜像 `MANIFEST.sha256` 与私有清单同一文件，哈希同为 `ecbdcdac8a1f7be88601e3f65e46f700e523a7cb0e444f8dfbd17a1db1b3b299`。

## 四、可复核 SHA256 对应表（实测）

| 文件 | SHA256 |
|---|---|
| task.json（原始任务，私有与镜像一致） | 903005c72ee36956ca195addd244a1e1587eba09b69e3aa13675fc15a0b84acd |
| EXECUTION-REPORT.md（私有 outbox 与镜像一致） | 38f0ad728e04e5cf649f5b256bc49a25c243ebcffe934f16fc551aa1485b98f6 |
| MANIFEST.sha256（私有与镜像一致） | ecbdcdac8a1f7be88601e3f65e46f700e523a7cb0e444f8dfbd17a1db1b3b299 |
| status.json（镜像，最终状态副本） | 4ae55b4cac88421bc37e41ea5ba4a5fcc5a4e1b0b5f2ae8e705f3b04d7ec4c10 |
| authorization-summary.json（镜像，无签名值） | 8641310c9a6bd971dae601bb8df91821399028127b9008ac67ba4b1e46f261ce |
| audit-excerpt.log（镜像） | c54c3a21d8c2f372c8f2cd8a34926afebb018c240b2f91d3d62348fa4f85aac5 |

## 五、已知证据缺口（如实保留）

1. 无独立 `authorization_consumed` 审计事件，消费靠 task-index 状态推导（见第二节）。
2. 执行器未实际查询系统状态，报告为模板（见第三节）。
3. 验证器无独立版本号，以 commit 标识。
以上为后续改进项，本补充不伪造、不回改历史。
