# STAGE4-4C-REMEDIATION-003-SUPPLEMENT-003

状态：整改完成，停等 ChatGPT 独立复核。**不宣布生产安全通过。**
边界：仅独立整改目录；未合并 Stage3；未改历史账本/报告/否决记录；
未启动 022459；未进入 4D；未调用真实模型 API；费用 ¥0。
私有仓既有未提交改动 `collaboration/state/audit-log` 未触碰。

备份：修改前完整备份 SUPPLEMENT-002 目录
`backup/STAGE4-4C-REMEDIATION-003-SUPPLEMENT-002-before-003.tar.gz`
（SHA256 `db108562…e67`，见 backup/BACKUP.sha256），解包恢复与原目录
`diff -r` 无差异。

## F1 审计事件保留字段覆盖（code/audit_service.py）

- 服务端保留字段白名单 `RESERVED_EVENT_FIELDS =
  {seq, prev_hash, entry_hash, signature, _client, _nonce}`；客户端事件
  含任一保留字段、任一 `_` 前缀键（服务端命名空间）、非 dict、非字符串键，
  在加锁/写入**之前**拒绝（HTTP 403），零审计链污染。
- 服务端独立生成保留字段；构造顺序改为 `{**event, seq, prev_hash,
  _client, _nonce}`，即使校验被绕过服务端值仍胜出（纵深防御）。
- append 前验证既有链 seq 连续、prev_hash 链正确；链已损坏拒绝追加。
- 重放防护：保留字段攻击不能覆盖 `_nonce/_client` 绕过 nonce 单次性；
  非 append 端点 nonce 检查补跨进程文件锁（原仅进程内锁）。
- 同类 `**event` 模式一并修复：`budget_guard.FileAuditSink.append`、
  `RemoteAuditClient.append`（客户端预检）、`ledger._append_freeze_audit`
  （含 research_key/local_entry_hash 保留）。
- 嵌套对象内的同名字段（如 `{"nested":{"seq":99}}`）是普通数据，允许；
  保留语义仅限条目顶层。

## F2 生产模式强制受信 Token 配置（budget_guard.py / per_request_caller.py）

- `TrustedBudgetConfig(trusted=True)` 直接构造被拒绝：trusted 只能由
  `from_protected_file(path, pinned_sha256)` 以私有 load token 铸造；
  记录来源路径、source/pinned SHA256 溯源。
- `verify_provenance()` 重读文件：trusted、溯源完整、文件哈希仍等于
  pinned、解析字段与对象值一致；加载后文件被替换/删除均检出。
- `PerRequestCaller(production_mode=True)` 构造时强制：配置类型须恰为
  `TrustedBudgetConfig`（子类/dict/None/字符串拒绝）、`trusted is True`、
  溯源复核通过；否则构造即拒绝、零发送。每次发送前 `_once` 重新复核
  （文件替换在运行期同样零发送）。
- `production_mode` 须恰为 True/False（1/"true"/None 拒绝，无 truthy 绕过）；
  `production_mode`/`trusted_config` 只读，测试对象不能翻转为生产。
- 生产入口 `PerRequestCaller.for_production(ledger, transport,
  config_path, pinned_config_sha256, ...)`：配置只能来自受保护文件+固定
  哈希，禁止传入 production_mode/trusted_config 覆盖。
- 测试模式（production_mode=False）与生产明确隔离：直构配置仅测试可用。

## F3 回归与攻击测试（本地 Stub，零费用）

专项 `test_supplement003.py` **7/7**：
1. 保留字段逐个攻击（store/sink）拒绝，链与重放完好；
2. HTTP 恶意 writer 保留字段 403 零污染；损坏链拒绝追加；
3. 跨进程：8 进程并发 append seq 1..8 唯一无跳号、prev_hash 链正确；
   6 进程同 append nonce 恰 1 成功；6 进程同非-append nonce 恰 1 成功；
4. 密钥轮换：历史回执仍可验，新密钥回执须重新 pin 后才接受；
5. 生产门禁：测试/直构 trusted/错误类型/缺失/子类/非 bool 模式全拒零发送，
   合成证据生产仍拒，模式与配置不可变；
6. 配置文件攻击：错误 pinned 哈希、缺失文件、无 pin、for_production
   覆盖、加载后替换、加载后删除全拒零发送；
7. 测试模式隔离 + 并发预算检查/预留回归（总额 ≤¥1）。

002 回归 `test_supplement002.py` **9/9**（副本仅适配一处：production=True
调用方改走 from_protected_file+pinned 哈希，见
test_supplement002-regression-adaptation.patch；002 原件未改）。

## 修改文件与 SHA256（002 → 003）

| 文件 | 002 | 003 |
|---|---|---|
| code/audit_service.py | bea5d170…902b6 | adfa2f3c…dde5e |
| code/budget_guard.py | 93eb1549…948b0e0 | c14ad27b…5bc5bc2 |
| code/ledger.py | 444d0228…d8829beaa | 4ac6cbe3…b2cd4aa2 |
| code/per_request_caller.py | c832645f…524 | d8fbc800…482e07a67 |
| code/common.py | 44f893b3…cef（未改） | 同左 |

差异：audit_service-supp003.patch、budget_guard-supp003.patch、
ledger-supp003.patch、per_request_caller-supp003.patch。
测试结果：test-supplement003-results.json、test-supplement002-results.json。

## 未解决风险（不变，不因测试通过而消除）

- 无真实服务商单次硬顶证据，生产真实请求继续拒绝；无法保证单次 ≤¥1。
- 审计服务同机部署仅接口隔离，生产须独立主机 + TLS/mTLS + WORM 存储。
- max_tokens 服务端强制未验证；同模型六角色非独立事实核查。
- Python 进程内私有属性仍可被同进程代码篡改（`_production_mode` 等）；
  本门禁防的是误配置与普通调用方绕过，不是同进程恶意代码沙箱。
- 未合并 Stage3；合并须另行审查授权并全量重跑。

完成后停止，等待 ChatGPT 独立复核。不得自行宣布生产安全通过。
