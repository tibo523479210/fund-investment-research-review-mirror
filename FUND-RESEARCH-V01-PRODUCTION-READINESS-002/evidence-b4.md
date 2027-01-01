# B4 云 VPS + Object Lock/WORM 询价证据（只询价，不购买）

- 核实日期：2027-01-02
- 范围：公开定价/文档页检索；未登录、未下单、未创建资源。
- 需求：审计服务 1 核 1–2GB 起（TLS/mTLS 终止在 VPS 应用层）+ append-only/WORM 对象存储。
- 结论先行：**严格合规 WORM 且可自助开通，首选 AWS S3 Object Lock（Compliance 模式）；国内人民币/数据驻留优先选阿里云 OSS 保留策略（WORM）；腾讯云 COS 对象锁定功能真实存在，但官方文档标注仅白名单开放，是前置门槛；Cloudflare R2 只有 bucket lock 规则，不等同 S3 Object Lock Compliance，不能按等效方案计。**

## 计费假设（统一口径）

1. VPS 按月付刊例/常规价，不用新客秒杀价做长期基线；活动价单列备注。
2. 对象存储按两个存量档估算：10 GB-month、100 GB-month；标准存储层（锁定期间生命周期沉降/删除通常不生效，不能假设自动转归档层降本，见腾讯云文档）。
3. 请求量假设低频审计写入（<10 万次 PUT/GET/月），请求费在各家均在分/角量级，估算中单列说明、不并入合计；出网流量假设在套餐/免费额度内，超额另计。
4. 不含税、不做汇率换算（保留各家原生币种）；TLS/mTLS 证书若用自管 CA/免费证书，云厂商增量费用为 0，成本在域名与密钥保管。
5. **WORM 成本随保留期累积**：锁定对象在保留期内不能提前删除、持续计费。若每月新增 10GB、保留 12 个月，第 12 个月存量约 120GB，存储费约为 10GB 档的 12 倍，预算须按累积存量而非月增量算。

## 方案 A：AWS Lightsail + S3 Object Lock（USD）

| 项 | 最小/推荐配置 | 价格 | 币种 |
|---|---|---|---|
| VPS | Lightsail Linux 2 vCPU / 1GB / 40GB SSD / 2TB 流量（公网 IPv4）；推荐 2GB 档（60GB SSD / 3TB）跑 mTLS+审计代理更稳 | 1GB $7/月；2GB $12/月 | USD |
| 对象存储 | S3 Standard（前 50TB） | $0.023/GB-month | USD |
| 合计（推荐 2GB VPS） | +10GB 存储 | **约 $12.23/月** | USD |
| 合计（推荐 2GB VPS） | +100GB 存储 | **约 $14.30/月** | USD |
| 合计（最小 1GB VPS） | +10GB 存储 | 约 $7.23/月 | USD |

- Object Lock 真实支持：WORM 模型，Governance 与 Compliance 两模式；Compliance 模式下保留期内任何用户（含 root）不能删除/覆盖；另有 Legal Hold。开启后不可关闭、不可暂停版本控制。检索到的定价页未见 Object Lock 单独收费行，费用为存储+请求+出网（出网前 100GB/月免费后约 $0.09/GB，第三方汇总口径，下单前以计算器复核）。
- 官方 URL：
  - Lightsail 定价：https://aws.amazon.com/lightsail/pricing/?utm_source=accsly&utm_medium=referral&utm_campaign=vps
  - S3 定价：https://aws.amazon.com/s3/pricing/?sc_ichannel=ha&sc_icampaign=acq_awsblogsb&sc_icontent=news-resources
  - Object Lock 说明：https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock-managing.html
- 注意：Lightsail 价格随地域略有差异；S3 单价为美东口径，其他地域需复核。Lightsail 与 S3 分属不同计费，跨服务流量按规则计。

## 方案 B：阿里云轻量应用服务器 + OSS 保留策略 WORM（CNY）

| 项 | 最小/推荐配置 | 价格 | 币种 |
|---|---|---|---|
| VPS | 轻量应用服务器 2 核 2GB / 40GB ESSD / 200Mbps 峰值不限流量（常规月付；新客年付 38–68 元为活动价，续费约 459 元/年，不作基线） | 45 元/月 | CNY |
| 对象存储 | OSS 标准型 LRS（中国内地口径） | 0.12 元/GB/月 | CNY |
| 合计 | +10GB 存储 | **约 46.20 元/月** | CNY |
| 合计 | +100GB 存储 | **约 57.00 元/月** | CNY |

- WORM 真实支持：OSS 保留策略（Bucket 级 BucketWorm 与对象级 ObjectWorm 互斥，二选一）；锁定后保留期内任何用户（含资源拥有者）不能修改/删除，只能上传和读取；保留周期 1–25,550 天；创建后 24 小时待锁定窗口，锁定后不可删除/缩短、只能延长。官方称符合 SEC/FINRA 合规要求。
- 官方 URL：
  - OSS WORM 帮助：https://help.aliyun.com/document_detail/90585.html
  - OSS 保留策略（英文文档）：https://www.alibabacloud.com/help/en/oss/user-guide/oss-retention-policies
  - OSS 定价（国际站，标准 LRS >5GB 为 USD 0.0170/GB/月）：https://www.alibabacloud.com/en/product/oss/pricing?_p_lc=1
  - 轻量价格参考（阿里云开发者社区汇总，非定价页原文，置信度中）：https://developer.aliyun.com/article/1805222
- 注意：中国内地 OSS 0.12 元/GB/月来自阿里云开发者社区 2026-12-18 对官方定价页的汇总，国际站官方页为美元价；下单前须在控制台按目标地域复核人民币刊例。内地地域对外提供 Web 服务涉及备案要求，mTLS 若用自有域名需一并确认。

## 方案 C：腾讯云轻量应用服务器 + COS 对象锁定（CNY，有白名单门槛）

| 项 | 最小/推荐配置 | 价格 | 币种 |
|---|---|---|---|
| VPS | 轻量入门型 2 核 2GB / 40GB SSD / 2Mbps / 100GB 月流量（最小）；推荐 3Mbps / 200GB 档 | 最小 35 元/月；推荐 40 元/月 | CNY |
| 对象存储 | COS 标准存储 | 0.099 元/GB/月（活动页口径；个别地域文档例为 0.118 元/GB/月，如北京） | CNY |
| 合计（推荐 VPS） | +10GB 存储 | **约 40.99 元/月** | CNY |
| 合计（推荐 VPS） | +100GB 存储 | **约 49.90 元/月**（按 0.118 地域价约 51.80 元） | CNY |

- Object Lock 真实支持：对象级锁定，设 RetainUntilDate 后保留期内不可删除/修改、不可改存储类型与元数据；不支持解除或缩短、只可延长；存储桶开启 WORM 后不可关闭；官方称可满足 SEC 17a-4(f)、FINRA 4511、CFTC 1.31。
- **关键限制**：官方文档明示「对象锁定功能目前仅对白名单客户开放，请联系我们」；多 AZ 存储桶不支持；与智能分层互斥；保留期内生命周期沉降/删除不生效。**未确认白名单前不能把腾讯云列为可落地方案。**
- 官方 URL：
  - 轻量价格总览（2026-11-11 更新）：https://cloud.tencent.com/document/product/1207/73452
  - COS 对象锁定概述：https://cloud.tencent.com/document/product/436/55294
  - COS 活动/定价页（标准 0.099、低频 0.08、归档 0.03 元/GB/月）：https://cloud.tencent.com/act/pro/cos
- 注意：开发者社区文章多写轻量 2 核 2GB 为 45 元/月，与官方价格总览的 35/40 元档不一致，本证据以官方价格总览为准，购买页实时价复核。

## 对照 D：Cloudflare R2（仅对象存储，无 VPS；不等效 WORM）

| 项 | 价格 | 币种 |
|---|---|---|
| R2 Standard（2027-01-01 起新订阅） | $0.0185/GB-month；免费档 10GB-month + 100 万 Class A + 1000 万 Class B/月；出网免费 | USD |
| 10GB 存量 | 免费档内约 $0/月 | USD |
| 100GB 存量 | (100−10)×0.0185 ≈ $1.67/月（另加超额操作费） | USD |

- 锁定能力：bucket lock 规则按前缀设保留期/到期日/无限期，阻止删除与覆盖（含生命周期删除），单桶最多 1000 条规则。
- **不等效点**：S3 API 未实现 Object Lock 与版本控制；无限期锁定是「直到显式移除规则」，账号管理员可移除规则，没有 Compliance 模式那种「含管理员在内不可删」的保证。威胁模型若包含云账号凭证泄露，R2 不能替代 A/B 方案；仅防误删/脚本误操作时可用。
- 官方 URL：
  - R2 定价：https://developers.cloudflare.com/r2/pricing/
  - bucket locks 发布说明：https://developers.cloudflare.com/changelog/59/

## 对审计需求的落地要点（与询价相关）

1. TLS/mTLS 在 VPS 上自管终止即可，三家 VPS 均可；证书私钥与对象存储凭证分离保管，审计写入凭证只给 PutObject（及必要的保留设置）权限，不给删除权限。
2. Object Lock/WORM 只保证「写后不可改删」，append-only 语义需应用层配合：每批审计记录用唯一 key、哈希链串联、桶默认保留期兜底，避免覆盖同名 key 产生多版本计费膨胀。
3. 保留期一经锁定不可缩短（阿里/腾讯/AWS Compliance 均然），首次启用先用短保留期测试桶验证删除被拒，再上正式保留期，避免误锁大批数据持续计费。

## 未核实/下单前复核清单

- 阿里云轻量 45 元/月与内地 OSS 0.12 元/GB/月为开发者社区汇总口径，未取得内地站定价页原文，须控制台复核。
- 腾讯云 COS 对象锁定白名单资格、目标地域标准存储单价（0.099 vs 0.118）须向官方确认。
- AWS 目标地域的 S3/Lightsail 单价、请求与出网细则以 AWS Pricing Calculator 复核；Object Lock 无单独收费行系检索所见，计算器终确认。
- 各家活动价（阿里 38/68 元/年、腾讯 68 元/年等）均有新客/限购条件，未计入基线。
