# STAGE4-4C-REMEDIATION-001：4c验收问题整改

状态：整改完成，停等ChatGPT独立复核。未调用真实模型API、未产生费用、未修改原始4c执行记录与原始账本、未启动4d/022459、未修改Stage3/4a/4b历史验收记录。整改代码以独立文件交付（code/ + ledger.patch），**尚未合并进Stage3技能**，合并须另行审查授权。

## F1 预算冻结机制整改（最高优先级）

### 根因
编排器按**一次**请求预留（est_input=len(prompt+package_text)字符、est_output=max_out=2500），但4c真实Caller内部可发**第二次**实际HTTP请求（Schema重跑），并把两次usage**聚合**进同一预留结算；且Caller追加的FORMAT格式后缀不在编排器输入估算内。聚合实际费用因此超过单次预留¥0.004462，账本正确冻结。冻结本身无误，缺陷在预留粒度与Caller聚合设计。

### 修复（code/per_request_caller.py + code/ledger.py，差异见ledger.patch）
1. **逐实际请求预留/结算**：每次HTTP请求发送前单独reserve（按实际发送的完整文本长度+max_output_tokens估算，含格式后缀），按该请求自身usage单独settle；Schema重跑=新预留，禁止聚合。预留被拒（预算不足/冻结）时请求不发送。
2. **冻结不可自行解除**：reserve()在冻结时一律拒绝；唯一解冻入口`unfreeze_budget(authorization)`，普通执行流程/自动流程/操作人员无其他API。授权记录必填：authorization_id、authorizer_id（用户或受托批准人）、reviewer_id（独立审查人，须≠authorizer）、scope=budget_unfreeze、research_key（须与本账本一致）、freeze_id（须与当前冻结一致，防过期授权重放）、reason、issued_at。
3. **不可篡改审计**：冻结/解冻事件写入append-only哈希链`freeze_history`（seq+prev_hash+entry_hash），`verify_freeze_history()`可检出编辑/删除；直接改store文件清冻结会被哈希链检出。
4. **解冻不重置**：累计费用、角色费用、entries、research_key全部保留（代码断言解冻前后total_spent_micro不变）；不得删账目、重置预算或换run_id恢复——run_id本就不重置预算（同一research_key累计，4c已实证）。

### 专项Stub测试（test_remediation.py，零API，8/8通过，见test-results.json）
- T1 Schema重跑两次请求分别预留/结算、不冻结、over_reservation=0；
- T2 旧聚合结算模式复现超预留冻结（回归证明）；
- T3 冻结期间新请求被拒且transport未被调用（零发送）；
- T4a 无授权/批准人与审查人同人/错research_key/过期freeze_id解冻全拒；
- T4b 合规授权解冻成功，累计与条目不重置，哈希链有效；
- T5 篡改冻结审计记录被哈希链检出；
- T6 HTTP请求体max_tokens由参数驱动（见F2）；
- T7 无max_output_tokens拒绝调用。

## F2 API输出Token上限验证

### 4c实际链路核查（本地代码核查，未新增调用）
编排器max_output_tokens=2500 → 4c Caller**忽略该参数**、硬编码`--max-tokens 2500`调用连接器CLI → 连接器chat.py构造请求体`{"model":..., "messages":[...], "max_tokens": a.max_tokens, "stream": false}` POST至api.deepseek.com/chat/completions。结论分层：
- **已证明**：最终HTTP请求体确实包含`max_tokens=2500`（连接器代码逐行核查）；数值与编排器上限一致，但系硬编码巧合而非参数传递，改编排器上限不会自动传导（缺陷已由per_request_caller修复：build_payload参数驱动，T6本地验证2500/777均正确写入请求体）。
- **观察证据（非保证）**：4c记录中5次finish_reason=length的completion_tokens均恰为2500，与服务端执行上限一致；但这不能证明服务商在所有情况下强制执行。
- **未验证**：服务商服务端强制限制本身**未验证**，不得表述为"输出硬上限"。原4c报告"输出上限2500 token"应修正为"请求参数max_tokens=2500已传入服务商接口；服务端强制执行未验证，仅有截断恰停2500的观察证据"。原始报告不修改，本条为更正记录。预算安全不依赖该上限：逐请求预留+实际usage结算+超预留冻结兜底。

## F3 模型独立性限制（明确记录）
- 六角色使用同一DeepSeek Flash模型（deepseek-flash / DeepSeek-V4.1-Flash）。
- Audit不是独立外部事实核查；同模型语义审计不构成独立事实证明。
- 4c仅验证协作流程、证据隔离、规则执行与结构化审计流程；合成数据测试不证明真实研究能力，不得包装为真实投资结论。

## 未解决问题
1. 整改代码未合并进Stage3技能与正式Caller，合并须独立审查+用户授权；合并后须重跑Stage3全量测试确认无回归。
2. 服务商max_tokens服务端强制执行未验证（无新增真实调用授权下不可证）；预算兜底不依赖它。
3. 4c当时人工解冻动作的合规性仍待ChatGPT验收裁定，本整改只保证今后机制不可自行解冻，不追认当时动作。
4. Flash推理token截断、同模型相关性、4b数据限制、4d重复性未验证等原剩余风险不变。

## 文件
REPORT.md、MANIFEST.sha256、code/ledger.py、code/per_request_caller.py、ledger.patch、test_remediation.py、test-results.json。
