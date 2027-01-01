# STAGE3-TEST-RECONCILE-003 最终测试数量与证据一致性核对

只读核验，未重新执行测试，未修改 scripts/prompts/schemas/tests/历史结果/否决记录，未启动第四阶段/022459。依据：当前测试源码实际 `def test` 函数 + STAGE3-FINAL-AUDIT-001 原始执行日志（镜像 STAGE3-FINAL-AUDIT-001/*.log）+ tests/results/*.json。

## 1. 逐批统计表（用例数=unittest 测试函数数）

| 批次 | 文件 | 源码 def test 数 | 测试类数 | 静态 assert 出现次数* | 日志 Ran | 通过 | 失败 | 跳过 | 命令（001记录） | 退出码 |
|---|---|---|---|---|---|---|---|---|---|---|
| 原始 | test_pressure.py | 13（test01-test13） | 1 | 16 | 13 | 13（MANDATORY 12: 12/12） | 0 | 0 | python3 tests/test_pressure.py | 0（001报告记录，日志本身未含） |
| fix1 | test_stage3_fix.py | 13（A-M） | 1 | 13 | 13 | 13 | 0 | 0 | python3 tests/test_stage3_fix.py | 同上 |
| fix2 | test_stage3_fix2.py | 16（N1-Q4） | 1 | 16 | 16 | 16 | 0 | 0 | python3 tests/test_stage3_fix2.py | 同上 |
| fix3 | test_stage3_fix3.py | 19（R1-U2） | 1 | 13 | 19 | 19 | 0 | 0 | python3 tests/test_stage3_fix3.py | 同上 |
| fix4 | test_stage3_fix4.py | 26（V1-Z6，含Z6 G压力100轮=1用例） | 1 | 20 | 26 | 26 | 0 | 0 | python3 tests/test_stage3_fix4.py | 同上 |
| fix5 | test_stage3_fix5.py | 16 | 7 | 41 | 16 | 16 | 0 | 0 | python3 tests/test_stage3_fix5.py | 同上 |
| **合计** | | **103** | 12 | 119 | **103** | **103** | **0** | **0** | | |

*静态 assert 出现次数为源码 grep 计数，非实际执行断言数（循环/辅助函数内断言会多次执行，如Z6 100轮），不得与用例数混用。测试类别数另计：tests/README.md 列10个验收类别（多空独立…异常回滚），是类别不是用例。

## 2. 日志与源码对应关系
001六份日志逐行列出每个用例名+ok，与源码 def test 名逐一对应（pressure test01-test13、fix A-M、fix2 N1-Q4、fix3 R1-U2、fix4 V1-Z6、fix5 16项），Ran数与源码函数数逐批相等，无日志外用例、无源码未执行用例。results JSON：pressure mandatory_12 12/12（results数组12条，不含test13）、fix 13/13、fix2 16/16、fix3 19/19、fix4 26/26，与日志一致。

## 3. 102与103差异解释
- 103 = 实际执行用例总数 13+13+16+19+26+16（001/002报告口径，日志Ran合计）。
- 102 = README历史口径 12+13+16+19+26+16，其中原始批只计12项 mandatory，漏计 test13_e2e_mock_veto_defer_passes_gate。源码docstring明示 test13 为 "Extra (beyond 12)"，文件头 "12 mandatory pressure tests"；fix5历史汇总JSON regression 亦记 test_pressure 12/12、total 102。
- tests/README.md "原始十项" 是10个验收类别，与12 mandatory/13用例均非同一口径，属类别描述，未随用例扩充更新，易误读。
- 结论：无测试增减、无结果矛盾，纯计数口径差异。README 102不算造假但不完整；103为真实执行数。

## 4. 证据缺失清单
1. 退出码：六份日志本身不含退出码，仅001报告文字记录"退出码均为0"，无独立原始证据。
2. fix5 results JSON 为历史汇总（001已标注未被重跑覆盖），fix5本次证据仅日志；其 regression.total_ran=102 是102口径来源之一。
3. pressure results JSON 只记录12 mandatory，test13执行证据仅日志行，无结构化结果条目。
4. tests/README.md 10类别与12/13用例的映射关系无文档说明。
5. 实际执行断言总数无证据（仅静态grep），不得宣称。

## 5. 建议唯一准确口径
**"第三阶段本地Mock/程序测试共103个用例（原始13含12 mandatory+1 E2E、fix1 13、fix2 16、fix3 19、fix4 26、fix5 16），103通过、0失败、0跳过（001重跑日志）；历史102口径为漏计E2E用例的旧计数。"** 后续README/tests/README如需修正另行授权，本批次未改。

103项均为本地Mock/程序测试，不代表真实Provider验证。停等ChatGPT最终验收。
