# STAGE4-4C-REMEDIATION-003 生产安全最后整改报告

状态：整改完成，停等 ChatGPT 独立验收。未合并 Stage3 正式技能，未修改
4c 原始报告/历史账本/Stage3/4a/4b 记录，未启动 022459，未调用真实
模型 API，费用 ¥0。仅修改独立整改目录
`collaboration/evidence/STAGE4-4C-REMEDIATION-003/`。

## 备份（修改前）

- `backup/STAGE4-4C-REMEDIATION-002-before-003.tar.gz`
  SHA256 `7649f61bcb8ce90841809b05deb59d373e47838c3c6af1c5a085578918ce2d3f`
  （见 `backup/BACKUP.sha256`）。
- 恢复验证：解包至临时目录与原 002 目录 `diff -r` 无差异
  （RESTORE-VERIFY-OK）。

## F1 Ed25519

- 删除生产路径纯 Python Ed25519（002 的 `_scalarmult/_edwards/
  _xrecover` 等全部移除，grep 验证无残留）。
- 改用 libsodium（成熟审计 C 库，`crypto_sign_*`）经 ctypes 调用；
  libsodium 不可用时直接拒绝，无纯 Python 回退（失败关闭）。
- RFC 8032 标准测试向量 TEST 1/2 通过（公钥、签名、验签逐字节一致）。
- 跨实现互操作：libsodium 签名经 OpenSSL 3.0.13 CLI `pkeyutl -verify`
  验证通过；OpenSSL 签名经 libsodium 验证通过。
- 错误公钥、篡改签名、截断签名/公钥、非法编码（0xff×64）均拒绝。

## F2 外部审计

- 新增独立审计服务 `code/audit_service.py`：单独进程运行，Ed25519
  签名种子只存在于服务数据目录（0600），账本/执行进程不持有审计密钥。
- WORM 接口：仅 `POST /append`、`GET /entries|/anchor|/pubkeys`、
  `POST /rotate`（服务侧 admin token）；PUT/DELETE/PATCH 一律 405，
  无更新/删除端点。条目哈希链 + Ed25519 签名回执。
- `RemoteAuditClient` 从受保护配置 pin 服务公钥（含轮换前任公钥），
  逐条验签；审计不可用、回执/锚不一致、尾部截断时
  `verify_external_audit` 失败，解冻被拒（实测三类均拒绝）。
- 密钥轮换实测：轮换后新公钥生效、旧公钥保留历史、旧回执仍可验、
  伪造 admin token 轮换被拒（403）；恢复实测：服务重启同数据目录
  锚不变、链可验、解冻可继续。
- `FileAuditSink` 明确降为测试替身（`production_grade=False`）；
  Ledger 默认拒绝用其解冻，仅 `allow_test_audit_sink=True`（测试）
  例外。本地文件 sink 不宣称生产级独立防篡改。
- 诚实边界：本轮服务与账本同机不同进程，证明接口与密钥隔离；
  生产部署须置于独立主机/WORM 存储，否则同机 root 仍可攻陷两侧。

## F3 Token 预算

- 模板开销只来自 `TrustedBudgetConfig`：生产路径
  `from_protected_file(path, pinned_sha256)` 哈希 pin 校验，配置
  不可变；调用方传 `template_overhead_tokens`/`provider_hard_cap`
  等参数直接 TypeError 拒绝。
- 预留文本 SHA256 与实际 payload content SHA256 发送前比对，
  不一致释放预留并拒绝（记录双哈希于 caller records）。
- 服务商隐藏提示词：受信配置
  `provider_hidden_prompt_allowance_tokens` 显式声明才计入上界；
  未知（None）时上界不完整，残余风险只能由 F4 服务商硬顶覆盖，
  无已验证硬顶一律拒绝发送（失败关闭）。

## F4 服务商硬顶真实性（最高优先级）

- 删除 002 仅查字典字段的 `provider_hard_cap` 检查；裸 dict、
  未签名证明一律拒绝。
- 硬顶证明须为 Ed25519 签名 attestation，由受保护注册表中的
  trusted verifier 签署，规范化字段绑定：provider、account_id_hash、
  subkey_id_hash、cap_micro、currency=CNY、scope_research_key、
  scope_model、evidence_ref、evidence_sha256、verifier_id、
  issued_at/expires_at（≤24h 窗口、带时区、当前有效）、nonce。
- 每次发送前校验：签名、verifier 在册、scope 与本 research_key+
  model 一致、证据字节哈希与 evidence_sha256 一致、
  cap_micro ≤ 本地剩余预算（绑定关系逐请求复核）。
- 攻击实测全拒且零发送：调用方自签伪造、改额度保留旧签名、
  未签名 dict、无证明、scope 不符、币种不符、过期、cap>剩余、
  证据哈希不符、未知 verifier。
- 诚实结论：本环境无真实服务商额度证据，测试 attestation 由测试
  verifier 签署仅证明机制，不代替生产验证；**无真实可核验证据时
  生产真实请求仍被拒绝**，绝对 ¥1 上限仍依赖服务商侧硬顶真实存在。

## F5 攻击测试

`test_remediation003.py` 本地 Stub/攻击测试 **13/13 通过**
（`test-results.json`）：RFC 向量、跨实现互操作、错误签名/非法
编码、受信配置 pin/不可变、硬顶伪造/篡改/未签名/无证明、
scope/币种/过期/cap>剩余/证据/verifier、调用方参数注入、
远程审计解冻且累计不重置、FileAuditSink 生产拒绝、WORM 405、
尾部截断拒解冻、轮换+恢复、审计不可用拒解冻。零真实 API、零费用。

## 代码与差异

- `code/budget_guard.py`、`code/audit_service.py`（新增）、
  `code/per_request_caller.py`、`code/ledger.py`（仅加
  allow_test_audit_sink 与生产 sink 门禁、审计异常失败关闭）、
  `code/common.py`（Stage3 原件只读副本，SHA256 与技能内一致）。
- 差异：`budget-guard-003.patch`、`caller-003.patch`、
  `ledger-003.patch`（相对 002）。

## 未解决风险

1. 无真实服务商硬顶证据，生产发送保持拒绝；取得真实证据（子 key
   额度/预付余额/消费上限）并由可信 verifier 签署前不得放行。
2. 审计服务同机部署仅证明隔离接口；生产须独立主机/WORM。
3. libsodium 经 ctypes 调用，生产合并时应固定库版本并纳入依赖清单；
   环境缺库即失败关闭（可用性代价已明示）。
4. 服务商 max_tokens 服务端强制仍未验证（F2 历史结论不变），
   硬顶是唯一绝对费用防线。
5. 整改代码未合并 Stage3 正式技能，合并须另行审查授权并重跑全量测试。
