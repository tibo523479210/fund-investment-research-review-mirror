# STAGE3-FINAL-AUDIT-001 第三阶段最终独立验收证据包

审计时间：2027-01-02 00:04 CST 起。只读重跑：技能目录复制到 /tmp/stage3-audit/skill 后执行全部测试，原目录程序/提示词/规则/配置/测试/历史记录未修改（SKILL.md SHA256 1c9689bf…9f8、README.md 005a6198…e41，与 DOC-RECONCILE-002 后一致）。未启动第四阶段，未启动 022459 正式研究，未宣布第三阶段通过。

## 执行命令与结果（Python 3.12.3，逐文件 timeout 执行，退出码均为 0）

| 命令 | Ran | 通过 | 失败 | 跳过 | 耗时 |
|---|---|---|---|---|---|
| python3 tests/test_pressure.py（原始12项+1项E2E） | 13 | 13（MANDATORY 12: 12/12） | 0 | 0 | 0.362s |
| python3 tests/test_stage3_fix.py | 13 | 13/13 | 0 | 0 | 0.349s |
| python3 tests/test_stage3_fix2.py | 16 | 16/16 | 0 | 0 | 0.438s |
| python3 tests/test_stage3_fix3.py | 19 | 19/19 | 0 | 0 | 1.890s |
| python3 tests/test_stage3_fix4.py（含 G 双进程并发追加压力100轮 testZ6） | 26 | 26/26 | 0 | 0 | 3.146s |
| python3 tests/test_stage3_fix5.py | 16 | 16/16 | 0 | 0 | 0.088s |
| **合计** | **103** | **103** | **0** | **0** | |

历史口径 102/102 = 原始12 + fix1 13 + fix2 16 + fix3 19 + fix4 26 + fix5 16；本次 Ran 103 多出的 1 项是 test_pressure 的 test13 E2E mock（历史即存在，计在原始12之外）。与历史结果无通过/失败差异。

## 专项覆盖（均在上述文件内实跑）
- G 项并发及压力：test_stage3_fix4 testZ6_g_pressure_100_rounds，100轮双进程 barrier 同步追加，全过（fix4 26/26 内）。
- 历史否决状态保护：test_pressure test03_veto_add、test04_veto_reduce、test13 E2E veto→DEFER→gate；fix/fix2 否决文件缺失默认阻断、不自动创建 GENESIS。否决不可自动解除，本次实跑通过。
- 授权/隔离/哈希/重复执行/预算账本：fix1-fix5 内 HMAC 授权、bull/bear 隔离、哈希链、重复消费拒绝、ledger reserve/settle/超支冻结等用例全过。
- 测试输入及输出：每项输入/预期/实际记录在 results/*.json（pressure/fix/fix2/fix3/fix4 本次重写生成）；fix5 测试文件本身不写 results JSON，results/stage3-fix5-test-results.json 为历史汇总文件（本次未被覆盖，如实标注），fix5 本次证据为 test_stage3_fix5.log（Ran 16 OK）。

## 特别检查
- 真正调用当前最终代码：测试从复制的当前目录 import scripts/ 全部模块（common/isolation/gate_check/veto_state/ledger/audit_citations/run_research），代码 SHA256 清单见 code-sha256.txt（33 文件：scripts/tests/prompts/config/schemas + SKILL.md/README.md）。
- Mock 替代：仅模型调用层用 MockCaller（模拟数据，第三阶段设计如此）；隔离/门禁/否决/账本/审计逻辑为真实代码。真实 Provider、真实数据、真实模型语义审计仍未验证。
- 绕过/弱化/跳过：无 skip（日志无 skipped，unittest_skipped=0），无失败被掩盖，退出码全 0。
- 与历史结果差异：results JSON 逐项 diff 仅临时目录路径、run_id、pid、时间戳、run 相关包哈希不同；通过数、判定内容一致。fix3 结果与历史逐字一致。

## 证据清单
- REPORT.md（本文件）
- test_*.log ×6（完整 unittest 输出）
- results/*.json ×6（fix5 为历史汇总，见上标注）
- code-sha256.txt（当前代码版本 0.1.0-stage3-fix5 文件哈希）
- MANIFEST.sha256（本包文件哈希）

## 未完成项（如实报告）
- 公开镜像同步未执行：执行 git 操作时系统执行风险检查拦截，要求用户明确确认后才能在协作/镜像仓库内运行 git 并推送。证据包已组好在本地，待用户确认后提交私有仓并同步镜像。
- 停等 ChatGPT 独立验收。
