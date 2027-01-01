# STAGE4-4C-REMEDIATION-003-SUPPLEMENT-002 报告

状态：针对 SUPPLEMENT-001 复核三问题整改，停等 ChatGPT 独立复核及
用户最终授权。**不宣布生产安全通过。**只在独立整改目录工作；
未合并 Stage3，未修改历史账本/历史否决/Stage3/4a/4b 记录，未启动
022459，未进入 4d，未调用真实模型 API，费用 ¥0，未为取证发起付费请求。
修改前备份 SUPPLEMENT-001 全目录 tar+SHA256（backup/），解包恢复
diff -r 无差异。

## 一、外部审计服务（code/audit_service.py 重写）

- 监听可配置 `--host`；非回环绑定无 TLS 证书+私钥+mTLS 客户端 CA
  直接拒绝启动；回环明文仅 `--allow-plaintext-loopback`（本地测试，
  非生产）。客户端同样拒绝非回环明文 URL。
- /append 可靠身份认证：每请求 Ed25519 签名
  （method|path|sha256(body)|timestamp|nonce），身份注册表为服务侧
  文件 {client_id:{role,public_key_hex}}；时间戳偏移 ≤300s；
  nonce 单次使用（append nonce 持久化于条目内，其余 fsync 重放日志）。
- 权限分离：writer 仅 /append，reader 仅 /entries|/anchor|/pubkeys，
  admin 仅 /rotate，三者互不可越权（实测 403）。旧版 body 内
  admin_token 已删除。账本进程只持有自身 writer/reader 客户端种子，
  永不持有审计签名密钥。
- 并发：进程内锁+跨进程文件锁串行化 seq 分配/追加/轮换；24 并发
  写入 seq 恰为 1..24 无冲突无跳号。
- 防注入/重放/DoS：未授权/伪造签名/重放 nonce/过期时间戳全 403；
  body ≤64KiB（413）；每客户端+IP 限流 120/min（429）；socket 超时。
- 持久化后回执：write+fsync(文件)+fsync(目录) 成功才返回签名回执；
  持久化失败回滚截断、503、无回执、链不变、seq 可续（实测）。
- WORM：接口无更新/删除（405）；但单机可变磁盘不宣称生产 WORM，
  也不再把单机不同进程描述为生产级独立审计。

### 独立主机部署方案（未执行）
审计服务部署独立主机/独立账号：`--host <内网IP> --tls-cert/--tls-key
--client-ca`（mTLS 双向，TLS≥1.2），身份注册表与数据目录 0600、
仅服务账号可读；存储用对象锁 WORM 桶或 append-only 卷并定期锚定
哈希到外部系统；账本侧 pin 审计公钥（含轮换前任）+ CA + 客户端证书；
防火墙仅允许账本主机访问。本地实测真实 mTLS 握手：带客户端证书
append/verify 通过，无客户端证书被拒。

## 二、服务商硬顶证据（budget_guard.py / per_request_caller.py）

- 真实证据必须由受信 Verifier 核验：生产模式要求证据**材料**
  （bytes）本身，解析字段（provider/account/subkey/cap/cap_kind/
  currency/quota_version/source_type）与 attestation 逐项一致且
  SHA256 匹配；仅 evidence_ref+签名声明一律拒绝。
- 账户/子Key/币种/额度/有效期（≤24h）/作用范围
  （research_key+model）全核验；provider/account/subkey 必须等于
  **受信配置期望值**，不接受 attestation 自称。
- 与服务商控制台/API 配置一致性：证据材料须为
  provider_api_readback 或 provider_console_export 且核验方式相应；
  synthetic_test 证据生产模式拒绝。当前无真实证据 → 生产真实请求
  继续拒绝（Stub 合成证明只在显式 production_mode=False 机制测试）。
- 失效机制：受信撤销注册表（revoked attestation/evidence 哈希）+
  quota_version 绑定，额度变更（版本不一致）即失效；过期拒绝。
- 原子性：硬顶核验与预留经 Ledger.reserve_with_gate 在跨进程锁内
  对最新账本原子执行，核验失败零预留零发送；并发竞态实测总额 ≤¥1。

## 三、单次费用上限（诚实区分四层）

| 层 | 含义 | 能否保证单次 ≤¥1 |
|---|---|---|
| 本地预留预算 | 峰时价×token 上界的事前预留 | 否：实际 usage 可超预留 |
| 服务商账户累计上限 | 账户/子Key 累计消费天花板 | 否：天花板不 bound 已花金额，单次仍可超 |
| 服务商单次请求上限 | per-request cap | 是（若真实存在且 ≤min(剩余,¥1)） |
| 实际结算费用 | usage×价，事后入账 | 事后事实，超限靠冻结止损 |

**明确宣布：若服务商不提供可验证的单次硬费用上限，无法保证单次
请求绝对不超过 ¥1。**max_tokens 参数与 Stub 测试不冒充真实硬顶；
事后冻结 ≠ 事前防超。代码据此只接受 cap_kind=per_request 且
cap≤min(剩余,¥1) 作为单次证明，cumulative_* 一律拒绝；每条调用
记录 budget_layers 四层分离（本地预留/单次上限/累计上限=None/
实际结算）。

## 四、攻击测试（test_supplement002.py，9/9 通过）

1. 未授权审计写入、reader 写/writer 读/writer 轮换越权、伪造签名、
   重放 nonce、过期时间戳全 403；admin 轮换后旧回执仍可验。
2. 并发审计写入 24 线程 seq 1..24 唯一无跳号。
3. 审计回执伪造（假服务器）客户端拒绝；断网 fail-closed；
   明文非回环客户端/服务端双拒绝。
4. 持久化失败：无回执、链完整、seq 续排。
5. 证据缺失/哈希不匹配/合成证据生产模式/累计上限冒充单次/
   单次上限 >¥1 全拒绝零发送。
6. 额度撤销、quota_version 变更、证据过期、无受信期望值全拒绝。
7. 并发硬顶检查+预留竞态：总额 ≤¥1，拒绝路径零发送。
8. 单次超限 usage：四层分离记录、实际费用如实入账、冻结后零发送。
9. 限流、超大 body 413、真实 mTLS 通过/无客户端证书拒绝。

全部拒绝路径验证零发送或已发生费用正确记录。零真实 API、零费用。

## 五、文件与哈希（修改前后）

| 文件 | SUPP-001 SHA256 | SUPP-002 SHA256 |
|---|---|---|
| code/audit_service.py | 84c5bba72f5eaa0b… | bea5d17013198157… |
| code/budget_guard.py | 847e9cd777606d64… | 93eb154986b3c528… |
| code/common.py | 44f893b331b4db0b… | 44f893b331b4db0b… |
| code/ledger.py | aff551eaab22ed69… | 444d0228c2d18040… |
| code/per_request_caller.py | f40ba409e9cf4534… | c832645f1d782375… |

新增：REPORT.md、MANIFEST.sha256、test_supplement002.py、
test-supplement002-results.json、backup/、*-supp002.patch（逐文件差异）。
未修改任何既有目录文件。

## 六、未解决风险 / 回滚

1. 无真实服务商单次硬顶证据，生产真实请求仍拒绝；服务商是否提供
   per-request cap 未核实，不得假设。
2. 审计独立主机/WORM/mTLS 证书体系为部署方案，未实际部署；
   同机测试只证明接口与隔离，不证明生产独立性。
3. 身份注册表、受信期望值、撤销注册表、Verifier 公钥的生产下发
   与轮换流程未建立（须受保护配置+哈希 pin）。
4. 限流为单机内存实现，多实例部署须网关层限流。
5. 整改未合并 Stage3，合并须另行审查授权并全量重跑。
回滚：停用本目录即回滚（未合并正式技能）；账本/审计记录保留不删，
冻结不得清零；备份 tar 可恢复 SUPPLEMENT-001 并校验哈希。
