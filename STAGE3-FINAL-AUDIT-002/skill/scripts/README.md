# scripts（第三阶段已实现）
- run_research.py 九阶段编排唯一入口；模型经注入 caller（MockCaller 模拟/真实 provider 后续阶段接线），不写死连接器路径与价格
- gate_check.py 独立门禁进程：退出码 0 通过 / 2 阻断，无跳过参数
- veto_state.py 否决状态追加式哈希链+独立锚点+文件锁+授权注册表；writer 仅角色标记非身份认证（软件逻辑约束）；普通 decision 不得解除有效否决，release 须预注册授权；状态文件缺失阻断不自动初始化，首次初始化走 initialize_state 授权流程
- ledger.py 持久化预算账本（同基金同目标累计¥1、重启拆分不重置、调用前预留调用后结算、角色独立、价格类型/正负/过期校验）
- isolation.py Bull/Bear 输入包隔离、清单与 SHA256
- audit_citations.py 程序编号审计+模型语义审计合并（模型结果必须结构化覆盖全部论点，任一隔离即隔离）与隔离区强制
- common.py 枚举/哈希/config/schema 校验共享
