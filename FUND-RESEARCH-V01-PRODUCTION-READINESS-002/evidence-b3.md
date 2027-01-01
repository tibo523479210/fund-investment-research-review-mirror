# B3 证据：路线丙 OpenRouter 服务商侧额度限制 / 路线乙 DeepSeek 账户余额硬停

- 核实日期：2027-01-02
- 方法：仅公开网页搜索与 fetch 官方文档；未登录、未付费、未调用任何 API。
- 证据等级说明：下文区分「官方明示」与「由官方明示推导 / 本次未找到官方明示」。未找到 ≠ 服务商绝对不存在该功能，只表示本次核实的官方页面未给出可依赖依据，生产设计不得假设其存在。

## 结论先行

1. **路线丙 OpenRouter：有服务商侧单 key 累计额度，但不是精确到分毫不超的硬天花板。** 可给单个 API key 设 USD credit limit，可选 daily/weekly/monthly 重置或不重置（终身累计）。但官方明示：已开始的请求可完成并使支出越过 limit；原生 web search 可使 key 超限达「一次请求搜索费用」；BYOK 默认不计入 limit；开启 auto top-up 后账户余额会被自动补回。另有账户余额与 in-flight 预估预算两层，超限以 402/403 拒绝新请求。单次请求没有官方的「总金额硬上限」字段，只有 `provider.max_price`（每百万 token 单价过滤）+ `max_tokens`/prompt 长度间接约束。
2. **路线乙 DeepSeek：官方依据是账户级预付余额池 + 余额不足 402，不是单 key 额度。** 本次核实的官方定价、余额、限流、Fetch 页面均未给出单 key 消费上限、单次金额上限或周期重置额度；余额按 token×单价直接扣，先扣赠送余额。余额是否「绝不为负、单次大请求预授权拦截」官方页面未明示，不能把余额池宣称为数学上严格不超支的硬帽，只能称为「余额耗尽后拒绝、充值后才可重试」的硬停机制，且所有 key/模型共用同一池。
3. 两条路线共同风险：价格都可变。OpenRouter 默认路由按实测有效价/速度/可靠性加权随机选 provider，同一模型不同 provider 价格不同，fallback 按实际应答模型计价；DeepSeek 官方保留调价权，且高峰价为闲时 2 倍、模型版本映射可变（如旧名由新模型服务并按 Flash 价计费）。

---

## 一、路线丙：OpenRouter 服务商侧额度限制

### 1.1 限制分层（官方明示）

OpenRouter 官方 Limits 页把限制分为三类：Credit limits（账户余额、per-key credit caps、in-flight spending budget，超限 402）、Budget limits（guardrail / workspace / key 自身额度花完，超限 403）、Rate limits（429）。

- 来源：https://github.com/openrouterteam/docs/blob/HEAD/api_reference/limits.mdx
- 注：该 URL 为 OpenRouterTeam 官方文档仓库中的 Limits 源文件，本次 fetch 时页面显示 crawl 于 2027-01-01 20:09 UTC。

### 1.2 单 key / 累计 / 重置边界

| 维度 | 官方边界 |
|---|---|
| 单 key | `limit` 是单个 API key 的可选消费上限，单位 USD（1 credit = $1）；`limit=null` 表示无上限。`GET /api/v1/key` 的 `limit/limit_remaining` 只描述该 key 上限，不等于账户总余额。 |
| 累计窗口 | `limit_reset` 可为 `daily` / `weekly` / `monthly` / `null`；`null` 为 all-time（终身累计、不重置）。窗口内 `limit_remaining = max(0, limit - 窗口内计入支出)`。 |
| 重置时刻 | Budget spend windows 为 UTC：daily 每日 00:00 UTC，weekly 周一 00:00 UTC，monthly 每月 1 日 00:00 UTC；lifetime workspace budget 永不重置。Learn 页同样写 key reset 为 daily/weekly/monthly at midnight UTC，不设 reset 即 usage 一直累加。 |
| 账户累计 | 账户余额 = `total_credits - total_usage`（`GET /api/v1/credits`，需 management key 或 org-admin/owner 个人 key）。这是全账户池，不是单 key 池。 |
| 叠加顺序 | Budget limits 每笔付费请求按 guardrail → workspace → key 自身 limit 顺序检查，先花完者先拦截；`effective_budget` 是最先拦截的预算。 |
| BYOK 例外 | `include_byok_in_limit=false`（默认语义）时，自带 provider key 的外部 BYOK 推理费用不计入 key limit；设为 true 才计入。 |
| 自动补款例外 | FAQ 明示可设 auto top-up，余额低于阈值自动补回。因此只靠「账户余额」做硬停时，auto top-up 开启即失效；key 的终身 limit 不因补款重置。 |

来源：
- https://github.com/openrouterteam/docs/blob/HEAD/api_reference/limits.mdx
- https://learn.openrouter.ai/courses/first-request/create-an-api-key
- https://github.com/openrouterteam/docs/blob/HEAD/faq.mdx

### 1.3 超限行为（官方明示，含状态码歧义）

- 账户余额为负时可出现 402，含 free models；充值使余额 >0 后恢复。
- `error.metadata.limit_source` 区分来源：`openrouter_credits`（余额不能覆盖/单次太贵）、`openrouter_key_limit`（key 额度耗尽）、`openrouter_in_flight_budget`（在途预算满，带 `Retry-After`，等待结算后重试）；guardrail/workspace/key budget 拦截则为 403 且在到达 provider 前失败，`resets_at` 前重试会同样失败、无 `Retry-After`。
- **状态码歧义是生产要点**：同一 Limits 页既把 credit limits（含 per-key caps）归为 402，又把「key 自身 limit 花完」归入 403 budget limits，并在 402 处理中列 `openrouter_key_limit`。因此客户端不得只按 402/403 判断，必须解析 `limit_source`（及 `reason`）。
- 恢复路径：key 额度耗尽 → 提高 limit 或等 `limit_reset` 重置；余额不足 → 充值；in-flight 满 → 等 `Retry-After`。

来源：https://github.com/openrouterteam/docs/blob/HEAD/api_reference/limits.mdx

### 1.4 为什么不是精确硬天花板（官方明示的超限缝隙）

1. **已开始请求可越限**：官方 Learn 页标题即 “A credit limit isn't an exact spending ceiling”：key 达到 limit 后新请求被拒，但已开始的请求可完成并使支出超过 limit；$100 终身或 $25/日示例都不能保证严格最大值，官方建议留 headroom，且明说 headroom 只是降风险、不是保证。
   - 来源：https://learn.openrouter.ai/courses/first-request/create-an-api-key
2. **原生 web search 可越限**：Limits 页明示 provider 运行的 native web search 可使 key 超过 limit，幅度为一次请求的搜索费用。
3. **预估不含全部费用**：in-flight 预估覆盖 input tokens + `max_tokens` 允许的 completion（未设时用固定 per-request cap），但 per-request fees 与 plugin charges 不在预估内；请求完成时扣费，hold 在结算窗口后释放。in-flight 预算为当前余额的某个比例、上限封顶、跨账户全部付费请求共享，比例/天花板/豁免阈值动态管理且不公布固定数；余额达阈值以上可不受其约束。
4. **余额可为负**：官方以「negative credit balance」描述 402 情形，说明账户余额层本身不是绝不为负的数学硬帽。

来源：https://github.com/openrouterteam/docs/blob/HEAD/api_reference/limits.mdx

### 1.5 单次请求边界

- 本次核实未找到官方「单次请求总 USD 硬上限」字段。
- 可用的单次约束是组合推导：`provider.max_price` 过滤 provider 单价（如 `{"prompt":1,"completion":2}` 表示 prompt ≤$1/M、completion ≤$2/M），无 endpoint 在价内则请求不运行；但 `max_price.request` 只限 per-request fee、不限制 token charges，且未列 per-request 价的 endpoint 按 0 处理、永不被该项过滤。单次总价仍取决于 prompt 长度、实际输出、`max_tokens`、cache、reasoning/image/per-request/plugin 等计费项，须在客户端以 `max_price × token 上限 + 附加费` 自行估算并留余量。
- in-flight 的 `weight_exceeds_budget` 可在单次预估大于整个在途预算时以 402 拒绝，重试无用，须降 `max_tokens`/prompt 或充值；但这是在途预算而非用户可设定的单次金额帽，且参数不公布。

来源：
- https://github.com/openrouterteam/docs/blob/HEAD/guides/routing/provider-selection.mdx
- https://github.com/openrouterteam/docs/blob/HEAD/api_reference/limits.mdx

### 1.6 模型路由与价格变化风险（官方明示）

- FAQ：OpenRouter 透传底层 provider 定价、推理不加价，但购 credits 收平台费（PayGo Standard 卡 5.5%、最低 $0.80；crypto 5%）；每个 model/provider 每百万 token 价格不同，请求后按 provider 处理的 token 数计算并从 credits 扣除。未用 credits 官方保留购买一年后过期权；未用 credits 退款须在交易后 24 小时内申请，平台费不退、crypto 不退。
- 默认路由不是最低价：按近期实测的 effective price（含真实 cache hit 率与 input/output 构成）、throughput、TTFT、429 率、reliability、tool-call quality 比较，接近最优者按份额加权随机；官方明说更快 provider 可收费更高仍赢得请求，路由在数分钟内随 provider 变快/变慢/可靠性变化而反应。`sort:"price"` / `:floor` 也只是最优先价格，仍计入可靠性等因素、仍随机分流，不是锁定最低价 endpoint。
- Provider fallback：provider 出错自动 fallback 到下一 provider；`models` 数组则跨模型 fallback，按实际应答模型价格计费，响应 `model` 字段显示实际模型。预设中也可放 fallback models。风险：若 fallback 链含更贵模型，单次与累计消耗速度可突变；只 pin 单模型时仍有同模型跨 provider 价差。
- 缓解的官方字段：`provider.only/order/ignore` 限定 provider，`allow_fallbacks` 控制备份，`sort:"price"`，`max_price` 单价过滤；但这些都不把未来 provider 改价锁死，生产须以实际 `usage.cost`/Activity 对账并定期复核模型 endpoint 价格。

来源：
- https://github.com/openrouterteam/docs/blob/HEAD/faq.mdx
- https://github.com/openrouterteam/docs/blob/HEAD/guides/routing/provider-selection.mdx
- https://learn.openrouter.ai/courses/control-routing/model-fallbacks

---

## 二、路线乙：DeepSeek 账户余额硬停机制

### 2.1 扣费与余额池（官方明示）

- 定价页：价格按每 1M tokens 列示，按 input+output token 总量计费；模型费用 = tokens × price；Search/Fetch 按次计费。费用直接从 topped-up balance 或 granted balance 扣除，两者并存时优先扣 granted balance。
- 余额接口文档：`is_available` 表示余额是否足够 API 调用；`balance_infos[]` 按 currency（CNY/USD）给出 `total_balance`（granted+topped-up）、`granted_balance`（未过期赠送余额）、`topped_up_balance`。
- 因此硬停的池子是**账户级**：同一账户的 key 共用余额；本次核实页面未给出把余额切分给单 key 的官方额度字段。限流页另明示并发按账户计算、与使用哪个 API Key 无关（deepseek-flash 2500、deepseek-v4-pro 500，超限 429），进一步说明 key 不是隔离单位（该条为并发，非消费额度，勿混同）。

来源：
- https://api-docs.deepseek.com/quick_start/pricing/
- https://api-docs.deepseek.com/api/get-user-balance/
- https://api-docs.deepseek.com/quick_start/rate_limit/

### 2.2 超限/耗尽行为（官方明示与推导边界）

- 官方 Fetch 指南明示：402 = “The account has insufficient balance.”；处理为「For HTTP 402, top up your account before retrying」，且 408/429/5xx 才等待重试。
  - 来源：https://api-docs.deepseek.com/guides/fetch/
- 结合余额接口 `is_available` = 余额是否足够 API 调用，可推导：余额耗尽/不足时 API 调用被 402 拒绝，充值前原样重试无意义；这与 429 并发/速率限制是两类故障，处理不可混同。
- **本次证据缺口**：公开搜索未直接返回 DeepSeek 通用 Error Codes 官方页 URL，本次未以第三方页面冒充官方依据。故「所有模型接口在余额恰为零时一律 402」的逐接口全称命题，本文件只以 Fetch 官方页 + 余额/定价官方页作组合依据；上线前如需逐接口断言，应再取得通用 Error Codes 官方页或在受控小额账户实测（本次任务禁止调用 API，未实测）。

### 2.3 单 key / 累计 / 单次 / 重置边界

| 维度 | 官方边界（本次核实范围） |
|---|---|
| 单 key | 未找到官方单 key 消费上限、单 key 余额切分或单 key 重置额度。不得假设可给某个 key 设服务商侧金额帽；隔离只能靠独立账户或客户端自记账（推导建议，非官方功能）。 |
| 累计 | 累计上限即账户可用余额（granted 未过期部分 + topped-up），模型、Search、Fetch、文件解析/OCR、语音等官方列示项目都从同一余额体系扣费（各项目单价见定价页）。赠送余额过期后不再计入 `granted_balance`，可用池会因此缩小。 |
| 单次 | 未找到官方单次请求金额硬上限或预授权冻结规则。单次费用由实际 token×当时单价决定；上下文 1M、最大输出 384K 只约束 token 量级，不等于金额帽。余额小于单次实际费用时是事前拒绝、截断还是扣成负数，本次官方页面未明示，**不能宣称绝不超支**。客户端须以 `max_tokens`、prompt 长度与当时高峰价自行设单次预算并预留余量。 |
| 重置 | 未找到周期重置额度；余额只随扣费减少、随充值增加，赠送余额有过期概念。402 不会因等待自动恢复，须充值后重试（Fetch 页明示）。 |
| 价格变化 | 定价页明示 “Product prices may vary and DeepSeek reserves the right to adjust them”，建议按实际用量充值并定期查该页。闲时价为高峰价一半；高峰为周一至周五 UTC 01:00–04:00、06:00–10:00（中国法定节假日除外），其余含周末/节假日全天为闲时。同一负载在高峰的余额消耗速度可达闲时 2 倍。 |
| 模型映射 | 定价页注：`deepseek-flash` 现由 DeepSeek-V4.1-Flash-1214 服务；旧名 `deepseek-v4-flash` 等仍接受但对应模型已退役、请求由新模型服务并按 Flash 价计费。模型名不变不等于底层版本不变。 |

来源：
- https://api-docs.deepseek.com/quick_start/pricing/
- https://api-docs.deepseek.com/api/get-user-balance/
- https://api-docs.deepseek.com/guides/fetch/
- https://api-docs.deepseek.com/quick_start/rate_limit/

---

## 三、对 B3 决策的直接含义（推导，非官方承诺）

1. 若要求「服务商侧可设累计帽」：OpenRouter 单 key 终身 limit（`limit_reset=null`）+ 关闭 auto top-up + BYOK 计入或禁用 BYOK + 留超限 headroom，是两路线中唯一有官方依据的服务商侧累计控制；但验收口径须写「新请求在达帽后被拒、已开始/搜索等可小幅越帽」，不得写「绝不超过 X 美元」。
2. 若要求「预付池耗尽即停」：DeepSeek 余额池可作账户级硬停，但隔离粒度是账户而非 key；要隔离项目/任务须独立账户或客户端账本。单次大请求与负余额边界官方未明示，须以客户端单次预算 + 低余额告警（查 `is_available/total_balance`，本次未调用）补足。
3. 两路线都须把价格变化写进预算：OpenRouter 固定模型+`max_price`+provider 白名单+禁用贵 fallback，并按实际应答模型对账；DeepSeek 按高峰价做预算并定期复核定价页。
4. 错误处理须分流：OpenRouter 解析 `limit_source/reason` 区分充值、等重置、等 `Retry-After`；DeepSeek 402 不原样重试、先充值，429 才退避。

## 四、来源清单（均为官方文档，核实日期 2027-01-02）

- OpenRouter Limits：https://github.com/openrouterteam/docs/blob/HEAD/api_reference/limits.mdx
- OpenRouter FAQ：https://github.com/openrouterteam/docs/blob/HEAD/faq.mdx
- OpenRouter Provider Routing：https://github.com/openrouterteam/docs/blob/HEAD/guides/routing/provider-selection.mdx
- OpenRouter Learn 创建 API key：https://learn.openrouter.ai/courses/first-request/create-an-api-key
- OpenRouter Learn 模型 fallback：https://learn.openrouter.ai/courses/control-routing/model-fallbacks
- DeepSeek Models & Pricing：https://api-docs.deepseek.com/quick_start/pricing/
- DeepSeek Get User Balance：https://api-docs.deepseek.com/api/get-user-balance/
- DeepSeek Web Fetch（402 定义）：https://api-docs.deepseek.com/guides/fetch/
- DeepSeek Rate Limit & Isolation：https://api-docs.deepseek.com/quick_start/rate_limit/
