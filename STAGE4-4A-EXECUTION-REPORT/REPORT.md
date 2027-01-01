# STAGE4-4A-EXECUTION-REPORT

授权 AUTH-STAGE4-4A-EXECUTION-001，仅 4a。执行时间 2027-01-02 00:41 CST（UTC 2027-01-01 16:41，闲时）。完成后停止，未进入 4b/4c/4d，未启动 022459。

## 模型与价格核实
- models 接口实测：`deepseek-flash` = DeepSeek-V4.1-Flash（context 1048576）；另有 deepseek-v4-pro，本次未调用。
- 官方价格（DeepSeek 平台页，2027-01-02 核实）：Flash 闲时 cache hit $0.003 / miss $0.15 / output $0.60 每百万 token，峰时（工作日 UTC 01-04、06-10）翻倍 $0.006/$0.30/$1.20；中文口径闲时 ¥0.02/¥1/¥4，峰时 ¥0.04/¥2/¥8。
- 最坏费用：4 次 ×（1000 输入 miss + 256 输出）峰时人民币口径 = ¥0.016192；美元口径按缓冲汇率 7.00 = ¥0.0170016。均 ≤ ¥0.05 硬上限，预检通过后才发请求。

## 执行结果
- 逻辑调用 1，实际请求 1，HTTP 200，耗时约 1.065s，finish_reason=stop。
- 输入为合成文本（全文与 SHA256 在 evidence.json），max_tokens=256，temperature=0，超时 60s。
- 原始 usage：prompt_tokens=53（cache hit 0 / miss 53），completion_tokens=21（reasoning 11），total=74。
- 响应 content 精确为 `{"status":"ok","value":42}`，Schema 校验通过。
- 实际费用（闲时人民币口径独立复算）：(53×¥1 + 21×¥4)/1e6 = ¥0.000137；峰时上界 ¥0.000274。余额执行前后均显示 ¥8.37（显示精度 2 位，差额小于显示粒度，与 usage 复算一致量级）。

## 预算账本
- 独立账本上限 ¥0.05；单请求原子预留 ¥0.004048（峰时满上限口径），成功后按 usage 结算 ¥0.000137，held=0，剩余 ¥0.049863。
- 全部事件在 evidence.json ledger 字段。

## Stub 测试（零费用，8/8 通过）
预算预置 ¥0.049 时预留拒绝；5xx/429 判传输重试；401 判不重试；截断/Schema 不合格判重跑；正常判 ok；held 占用预留且核账后释放。详见 evidence.json stub 字段。

## 隔离与禁止事项
未接入真实基金数据/持仓/行情/账户；未调用 Pro；未启动 022459；未进入 4b/4c/4d；输入仅合成文本；密钥经连接器代理注入，未出现在代码、日志或本报告。

## 文件
- REPORT.md 本报告
- evidence.json 原始响应、usage、账本、stub 结果
- MANIFEST.sha256
