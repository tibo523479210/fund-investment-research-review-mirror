# STAGE4-4C-REMEDIATION-002：预算门禁最后整改

状态：整改完成，停等ChatGPT独立验收。只改独立整改文件（code/），未合并Stage3正式技能；只跑本地Stub，未调用真实模型API、费用¥0；未修改原始4c报告/账本、Stage3/4a/4b历史记录；未进入4d、未启动022459。专项测试17/17通过（test_remediation002.py / test-results.json）。

## F1-1 输入Token预留准确性
- 本地无可靠DeepSeek tokenizer（无tiktoken/transformers，服务商分词器未随附），**不再用len(full_text)字符数冒充token数**（代码已删除该用法）。
- 改用经论证的保守上界 `input_token_upper_bound`（code/budget_guard.py）：字节级BPE下每个内容token至少编码1个UTF-8字节，故内容token数 ≤ UTF-8字节数；再加调用方必须显式声明的模板/特殊token开销`template_overhead_tokens`（测试用256）。上界偏松（英文约4倍、中文约3倍于典型token数），只会多预留、不会少预留。
- 预留覆盖实际发送的完整文本：prompt+随附材料+FORMAT后缀，Schema重跑提示词单独成请求、单独按其完整文本预留（A3实测两次上界6777/6832，分别结算不冻结）。
- 无法可靠计算一律拒绝发送（零发送）：overhead未知、文本非str/含孤立代理字符不可UTF-8编码、上界超过配置输入上限（默认10000）。
- 测试A1：长英文20000字符→上界20256；中文8000字符→24256（字符数口径会低估约3倍）；混合10000字符→14256；emoji/特殊字符9500字符→16256。A2三类拒绝均零发送。
- 残余假设（明示）：上界成立依赖字节级BPE与声明的模板开销；服务商若注入超出声明开销的隐藏系统提示，上界可能被突破——该情形由F1-4硬顶门禁兜底，见下。

## F1-2 解冻授权真实性
- 授权字典本身**永不被信任**。`unfreeze_budget`要求：authorizer与reviewer两人分别用Ed25519私钥对规范化授权字节（canonical_auth_bytes，含authorization_id/三方身份/scope/research_key/freeze_id/reason/issued_at/expires_at/nonce）签名；公钥来自构造时注入的受信注册表`trusted_identities`，不接受调用方随授权自带公钥。私钥在生产中不进账本/执行者进程，由批准人/审查人外部签名（sign函数仅供外部签名方与本地测试）。
- authorizer/reviewer/executor必须三方互异且各自在注册表中角色匹配；executor须与本账本executor_id一致。
- 校验scope、research_key、freeze_id绑定；issued/expires须带时区、窗口≤7天、当前时刻在窗口内（过期/未生效拒绝）。
- 防重放：authorization_id与nonce在账本内消费一次，并与外部审计记录交叉核对，重复使用拒绝。
- 任一验证失败一律拒绝解冻，冻结保持；解冻不重置累计/条目/research_key。
- 攻击测试C1全拒：无签名字典、攻击者密钥签名、用批准人密钥冒充审查人签名、executor与authorizer同人、过期授权、签名后篡改reason。C2双签合规解冻成功且不重置。C3重放旧授权、同authorization_id/nonce换freeze_id重签均拒，新授权可解冻。
- 实现说明：环境无cryptography/PyNaCl，Ed25519为RFC8032纯Python实现（仅验签在账本侧）；生产合并时应换用经审计的密码库并做互操作测试，纯Python验签速度慢（本次17项测试含多次验签约数十秒量级）。

## F1-3 审计防篡改
- 区分能力等级：本地SHA256哈希链只是**普通编辑检测**，不是防伪造——D注实测重写整条本地链可骗过本地校验。报告与代码注释均不再称其"绝对不可篡改"。
- 新增外部签名审计sink（FileAuditSink，独立目录）：冻结/解冻事件同步写入独立位置，每条链式哈希+HMAC签名，签名密钥存独立0600密钥文件、不入账本；账本只存最新回执锚{seq,entry_hash}。`verify_external_audit()`交叉核对：本地链有效、外部链+签名有效、锚一致、外部事件与本地事件逐条（event/freeze_id/local_entry_hash）一致。解冻前必须通过该核对，否则拒绝。
- 攻击测试D全检出且解冻被拒：修改本地记录、删除本地记录、重写整条本地哈希链、修改外部记录、删除外部尾部、无密钥重写外部链。
- 明示上限：攻击者若同时控制账本文件、外部审计文件**和**审计密钥，仍可伪造历史；本地文件sink证明的是接口与检出逻辑。生产部署必须接真正独立的append-only/WORM或远程审计服务，密钥由审计侧持有。

## F1-4 预算硬上限验证（诚实结论）
- 预留已按峰时价（peak=True）最坏口径，输入按字节上界，输出按max_tokens预留；在此前提下正常结算不超预留（A3）。
- **但现有架构无法保证绝对¥1上限**：服务商服务端max_tokens强制执行仍未验证（F2状态不变）；若服务商无视该参数，单请求实际费用可超过预留乃至全局¥1。B2 Stub实证：usage completion=500000时单请求结算¥4.2105>¥1，冻结只是事后记录，**事后冻结≠事前防超**。
- 安全拒绝机制（已实现）：真实发送前必须有新鲜（≤24h）服务商侧硬顶证明`provider_hard_cap`（预付余额/子key额度/服务商消费上限三类之一，含cap_micro与evidence_ref），且cap≤当前剩余预算；缺失、类型未知、过期、cap超剩余一律拒绝发送、零发送（B1三类全拒）。即：没有服务商侧硬顶，就不发真实请求。
- Stub测试中的硬顶证明是合成的，不证明任何真实服务商已设硬顶；正式运行前须由用户/运维在服务商侧实际设置并提供证据，合并审查时确认。

## 未解决风险
1. 整改代码未合并Stage3技能/正式Caller，合并须独立审查+用户授权，合并后重跑Stage3全量。
2. 服务商max_tokens服务端强制未验证；绝对上限依赖服务商侧硬顶实际落地（见F1-4），未落地前真实调用被门禁拒绝。
3. Ed25519纯Python实现待换经审计密码库+互操作测试；受信注册表与审计密钥的生产保管/轮换流程未定。
4. 外部审计生产形态（WORM/远程服务）未落地，本地sink不防"双文件+密钥"全控攻击者。
5. 输入上界依赖字节级BPE+声明模板开销假设；同模型独立性、4b数据限制等原剩余风险不变。

## 文件
REPORT.md、MANIFEST.sha256、code/budget_guard.py（新增）、code/ledger.py、code/per_request_caller.py、ledger-002.patch、caller-002.patch（相对001整改版差异）、test_remediation002.py、test-results.json（17/17）。
