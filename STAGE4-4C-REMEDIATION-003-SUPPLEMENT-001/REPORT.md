# STAGE4-4C-REMEDIATION-003 完整版补充报告（SUPPLEMENT-001）

状态：补齐完整版 F5 与交付要求，停等 ChatGPT 独立复核及用户最终授权。
未合并 Stage3 正式技能，未修改 4c 原始报告/历史账本/Stage3/4a/4b 及
REMEDIATION-003 原件，未启动 022459，未进入 4d，未调用真实模型 API，
费用 ¥0。本补充不宣布生产安全通过。

## 备份与原件不变证明

- 修改前完整备份 003 目录：
  `backup/STAGE4-4C-REMEDIATION-003-before-supplement.tar.gz`，
  SHA256 见 `backup/BACKUP.sha256`；解包恢复与原目录 `diff -r` 无差异。
- 003 共 14 文件，补充前后 SHA256 逐项一致（节选）：
  REPORT.md `cb128b41…ed6`、code/budget_guard.py `847e9cd7…037`、
  code/ledger.py `aff551ea…a4b788a`、code/per_request_caller.py
  `f40ba409…bc7f0e2`、code/audit_service.py `84c5bba7…ab14`、
  code/common.py `44f893b3…3cef`、test_remediation003.py
  `dc836024…82e`、MANIFEST.sha256 `af2dfa5e…64f`。
- 本补充目录 `code/` 为 003 代码只读副本，哈希与上列一致，未改代码。

## F5 补充攻击/故障测试（test_supplement.py，6/6 通过）

1. **服务商 usage 超出 max_tokens**：Stub 返回 completion=100000
   （上限 100），实际费用如实入账（>角色上限）、账本冻结；
   冻结后再次调用零发送（transport 计数不变）。
2. **过期/重复证据**：同一硬顶证明在有效期内且 cap≤剩余时可复用
   （逐请求复核绑定）；累计花费使剩余 < cap 后重放被拒、零发送；
   过期证明被拒、零发送。
3. **并发预算竞争**：8 进程 × 10 次预留（每次 ¥0.082，角色上限
   ¥0.2），恰 2 次成功、预留总额 ≤ ¥0.2，跨进程文件锁串行化成立。
4. **进程崩溃（预留后）**：子进程预留后 `os._exit` 硬崩溃，新实例
   将预留标记 orphaned 且继续占用预算（不静默释放）；TTL 过期
   sweep 后释放、剩余额度恢复。
5. **进程崩溃（传输中）**：transport 内硬崩溃、usage 未知，预留
   orphaned 挂账占用，不假设免费、不自动释放。
6. **并发授权/重复解冻**：6 线程同 authorization 并发解冻，恰
   1 次成功、其余拒绝；事后重放同一授权被拒；外部审计交叉核验通过。

全部拒绝路径均验证零发送，或已发生费用正确记录（第 1 项）。

## 全量测试结果

- 003 原测试复跑 `test_remediation003.py` **13/13 通过**
  （`test-results.json`）：RFC8032 向量、libsodium↔OpenSSL 互操作、
  错误签名/非法编码、受信配置 pin/不可变、硬顶伪造/篡改/未签名/
  无证明、scope/币种/过期/cap>剩余/证据/verifier 拒绝、调用方参数
  注入拒绝、远程审计解冻不重置、FileAuditSink 生产拒绝、WORM 405、
  尾部截断拒解冻、轮换+恢复、审计不可用拒解冻。
- 补充测试 `test_supplement.py` **6/6 通过**
  （`test-supplement-results.json`），见上。
- 合计 19/19，零真实 API、零费用。

## 与 REMEDIATION-002 逐项差异对照

| 项 | 002 | 003（含本补充） |
|---|---|---|
| Ed25519 | 纯 Python 实现 | libsodium（审计 C 库），缺库失败关闭；RFC 向量+跨实现互操作 |
| 外部审计 | 本地 FileAuditSink（HMAC） | 独立进程审计服务，密钥账本进程不持有，WORM 405，签名回执 pin 公钥；FileSink 降测试替身、生产解冻拒绝 |
| Token 开销 | 调用方声明 overhead | 哈希 pin 受信配置、不可变，调用方传参 TypeError；预留/payload 哈希比对 |
| 硬顶证明 | 查字典字段，可伪造 | trusted verifier Ed25519 签名 attestation，绑定账户/子Key哈希/cap/CNY/scope/证据哈希/≤24h，逐请求 cap≤剩余 |
| 并发/崩溃 | 未测 | 8 进程预留竞争、6 线程并发解冻恰一胜、预留后/传输中崩溃 orphaned 挂账+TTL 恢复 |
| 超限 usage | Stub 证明可破 ¥1 | 费用入账+冻结+后续零发送实测 |

## 独立部署方案（生产，未执行）

1. 审计服务部署于独立主机/WORM 存储，数据目录 0600，admin token
   仅服务侧；账本侧仅 pin 公钥（含轮换前任）。
2. trusted verifier 公钥注册表、TrustedBudgetConfig、身份注册表经
   受保护文件下发并哈希 pin；libsodium 固定版本入依赖清单。
3. 取得真实服务商硬顶证据（子 key 额度/预付/消费上限）后由可信
   verifier 签署 attestation；无真实证据保持拒绝发送。
4. 合并 Stage3 前另行审查授权并重跑 Stage3 全量 + 本 19 项。

## 回滚方案

- 本补充与 003 均为独立目录，未合并正式技能：回滚即停用整改目录、
  恢复 Stage3 原 Caller/Ledger（历史版本未改），账本与审计记录保留
  不删；003 备份 tar 可解包恢复并以 SHA256 校验。
- 已冻结账本不得以回滚为由清零累计或删除审计链；解冻仍走双签授权。

## 修改文件清单

新增目录 `STAGE4-4C-REMEDIATION-003-SUPPLEMENT-001/`：REPORT.md、
MANIFEST.sha256、test_supplement.py、test-supplement-results.json、
test_remediation003.py、test-results.json、code/（003 只读副本 5 文件）、
backup/（003 备份 tar + BACKUP.sha256）。未修改任何既有文件。

## 未解决风险

1. 无真实服务商硬顶证据，生产真实请求仍拒绝；绝对 ¥1 依赖服务商侧
   硬顶真实存在，Stub 签名不代替生产验证。
2. 审计服务同机不同进程仅证明隔离接口；生产须独立主机/WORM，
   同机 root 仍可攻陷两侧。
3. 服务商 max_tokens 服务端强制未验证；超限 usage 靠入账+冻结止损，
   单请求实际费用仍可能超预留（事后冻结 ≠ 事前防超）。
4. libsodium 经 ctypes，生产合并须固定版本；缺库失败关闭（可用性代价）。
5. 整改代码未合并 Stage3，合并须另行审查授权。
