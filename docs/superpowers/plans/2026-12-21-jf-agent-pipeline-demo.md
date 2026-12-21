# jf-agent-pipeline-demo｜Agno 原生基座实施计划

本计划替代 12 月 20 日版。依据 `openspec/changes/jf-agent-pipeline-demo/` 下的 design（8d6e0f6）、tasks（0ac1e97）及四份规格。编号对应原任务，责任角色和验收条件沿用 tasks.md。以下均待实施。

## 执行顺序与隔离条件

Write-plan 审批记录提交后才改实现。使用 Python 3.13、Agno 3.3.5 及现有锁定依赖。先做安全检查和第 1 批，再做 2–4，之后 5、6；7 随接口推进，8 最后执行。每批先补反例，运行指定测试确认预期失败，再实现、复测并回归前批。保留失败原因和通过证据，验证后更新 tasks.md 并分批本地提交。既有功能先回归，不重复建设。

代码路径相对 `backend/app/judgment_agent/`，测试与命令相对 `backend/`，另注明者除外。测试文件为拟新增或扩展，不表示已运行。

**清表前置保护**：先审查 `tests/conftest.py` 的 TRUNCATE 入口。未配置数据库时，用模拟连接执行 `uv run --frozen pytest -q tests/test_db_isolation.py`；验证拒绝非回环地址、非专用库、连接目标覆盖和隔离标记缺失，误配时清表 SQL 为零。保护生效后仅对本轮临时 PostgreSQL 配置 `JUDGMENT_TEST_DSN`，核实实际连接地址、端口、库名和账号。禁止在 91 库执行自动化清表。未配置时数据库测试明确跳过，不计通过。

## 1. 配置与迁移

改动 `core/config.py`、`core/tables.py`、`core/db.py`、`core/flow_graph.py`、`core/seed.py`、`core/seed_data.py`、`core/snapshot.py`。运行 `uv run --frozen pytest -q tests/test_native_config.py tests/test_native_migration.py`。

- [ ] 1.1 部署仅解析环境和凭证引用；缺项、非法类型报错，日志与快照不含密钥。
- [ ] 1.2 对格式 1 样本增量迁移 orchestration 双表。增加格式、父级、槽位和契约，旧入口与边按格式校验。复合父键、根和非根局部唯一索引替代全局顺序限制。七表增 remark，重复迁移核对旧图、备注及旧摘要不变。
- [ ] 1.3 按父级、槽位和正序号还原六类结构；拒绝跨版本父级、孤环、非法参数、未注册引用和重复位置。Parallel 保持并行。
- [ ] 1.4 发布后冻结配置及动态候选依赖闭包；覆盖重复导入、版本切换、备注变更、原版缺失及摘要不符。

## 2. 原生装配与授权

新增 `workflows/assembly.py`，复用 `agents/factory.py`、`models/registry.py`、`skills/resolver.py`、`tools/registry.py`、`tools/authz.py`、`tools/mcp_client.py`、`validators/contracts.py`。运行 `uv run --frozen pytest -q tests/test_native_assembly.py tests/test_resource_access.py tests/test_event_contract.py`。

- [ ] 2.1 按受控 component_id 定位运行，核对租户与摘要。用独享 Registry、Workflow.from_dict 及原生构造器绑定 Agent、Team、函数、子流程和会话库，装配不推理。
- [ ] 2.2 同一查询分别绑定 Step.executor 与 Agent.tools，校验签名和输入输出，缺必需参数不推理。分别配置 HTTP、模型、MCP、审核及作业超时，拒绝 Step 顶层 timeout。
- [ ] 2.3 按角色装配 Prompt、Skill、模型与输出 Schema；更换工作目录验证加载，空授权、越界路径、链接逃逸和撤权均阻断。
- [ ] 2.4 用本地 MCP 服务验证初始化、通知、发现和调用，25/23 夹具列双向差异；跨角色隔离，调用前复核，区分超时和认证错误。
- [ ] 2.5 验证 Java 提取建档至平台 04–08 的交接。03 空、多条和失败分开；08 校验合法外围栏、顺序、数量、来源、枚举与置信度，不代替走势初判。

## 3. 业务接口与字段契约

改动独立 `demo/business_service/`、`tools/business_http.py`、`validators/contracts.py`、`validators/mapping.py`、`runtime/dryrun.py`。运行 `uv run --frozen pytest -q tests/test_business_contract_v2.py tests/test_dryrun_v2.py`。

- [ ] 3.1 本地独立 HTTP 服务模拟 Java。按身份和枚举读取九字段事件、预览和底数，拒绝越权与任意地址；按租户、事件和业务版本幂等建任务。
- [ ] 3.2 C51 规格为 2380 元/吨，种子为到港量 2380 吨。加量纲冲突阻断用例，业务确认前不签收该样例；变更规格先重开。
- [ ] 3.3 事件与任务共用校验机制；严格检查类型、来源、单元和字段范围。部分非法整次拒绝，业务值不变。
- [ ] 3.4 字段与回执同事务提交；以租户、对象类型与编号、版本、单元和操作为键，同值复用、异值 409。独立 GET 核对目标和值，写接口回显正确但读回错误仍阻断。
- [ ] 3.5 dry-run 仅写租户及运行隔离草稿；无任务可预览，建任务与实写请求为零，核对拟写差异及原值未变。

## 4. 持久队列与恢复

改动 `main.py`、`api/routes.py`、`runtime/engine.py`、`runtime/worker.py`、`core/tables.py`，新增 `runtime/native_jobs.py`。运行 `uv run --frozen pytest -q tests/test_native_queue.py tests/test_unit_recovery.py`。

- [ ] 4.1 验证归属、版本及请求幂等。运行与独立会话号、快照和待投递状态提交后用稳定作业号 enqueue_job。注入断线，先按原号对账再补投。
- [ ] 4.2 在 AgentOS 异步生命周期管理 QueueWorker，隔离阻塞调用。测试续租、取消、停机和故障。仅领取 Workflow 作业，回调返回实例后 arun 或 acontinue_run。新链禁止调用旧 advance_run、NodeExecutor 与节点级 JobQueue。
- [ ] 4.3 flow_run 按 unit_key 记录计划、待写结果、摘要与回执；冲突重读合并，过期尝试不得覆盖，跨服务不持行锁。
- [ ] 4.4 推理前查回执并独立读回，已确认跳过，未提交优先复用原值，未知或冲突阻断。仅明确未提交且无可复用值才受控重算。

## 5. 放行与人工恢复

改动 `workflows/assembly.py`、`workflows/rules.py`、`runtime/waits.py`、`runtime/native_jobs.py`、`api/routes.py`。运行 `uv run --frozen pytest -q tests/test_native_review.py`。

- [ ] 5.1 Parallel 判别取证，Condition 不相关显式停止，证据齐备才初判。Router 验证 95 分直通、40 分转人工、规则拒绝、非法值报错及迟到证据不能重启。
- [ ] 5.2 仅转人工触发顶层 HumanReview；等待释放额度，存储失败、超时或未同意不建任务、不执行后续模型。重启后核验角色、租户、运行、会话、等待点与版本。拒审取消、冲突拒绝、重复同意不重复生效。
- [ ] 5.3 持久决定后 continue_job，续排失败按原决定核对。Workflow 加载原会话；额度耗尽后仅授权 requeue_job，记录原因与次数，拒绝并发重复恢复。

## 6. 动态分析与交接

改动 `runtime/dispatch.py`、`workflows/assembly.py`、`workflows/rules.py`、`agents/factory.py`。运行 `uv run --frozen pytest -q tests/test_native_dispatch.py`。

- [ ] 6.1 放行后建任务、取底数、拆题和报到；无人或缺题从报到点恢复，不重做上游。按任务版本、题号、分析师冻结计划。
- [ ] 6.2 动态 Parallel 只对需处理的单元建分支，每批最多 4 个，单副本跨运行共享 4 个分析推理许可。乱序与重复通知只汇合一次，失败保留成功同级。
- [ ] 6.3 必需结果通过且八组表单一致才交叉研判、出卡和有限复核。缺项、冲突或超限阻断，成功仅交接 READY_FOR_REPORT，不发布。

## 7. 联调与运行追踪

改动 `auth/context.py`、`api/routes.py`、`observability/events.py`、`observability/redact.py`、`web/index.html`。运行 `uv run --frozen pytest -q tests/test_native_trace.py`，对照实际接口复核页面。

- [ ] 7.1 保留库存示例。查询与恢复分别授权，跨租户 404、只读恢复 403；脱敏错误定位节点、来源和受阻后继，不记内部推理。
- [ ] 7.2 左侧真实步骤状态，右侧输入输出、校验、配置、实际工具调用、差异与汇合进度。刷新保留等待点，区分候选和已执行、作业尝试和推理次数。
- [ ] 7.3 中英文、不同模式使用独立运行号。注入 completed 但仅 12/13 回执，显示缺失单元，禁止标为已交接或已发布。

## 8. 联合验收与回退

执行 `uv run --frozen pytest -q tests/test_native_e2e.py tests/test_native_migration.py tests/test_native_load.py -rs`。

- [ ] 8.1 隔离多进程验证冻结、领取、路由、人工暂停、重启同意及 13 单元分派。第 12 份提交且第 13 个未开始时强退，租约失效、额度耗尽后授权恢复。无工具单次推理样例只补第 13 个，分析入口共 13 次、独立可读结果 13 份、汇合 1 次，不推广为任意故障窗口严格一次。
- [ ] 8.2 提交 100 个独立作业验证排队和终态，作业并发峰值不超过 4；另测跨运行分析模型峰值不超过 4，存储异常不得假完成。
- [ ] 8.3 授权联调默认 qwen3.6-plus，可选 deepseek-v4-pro。真实 Function Calling、HTTP 实写、独立 GET 按 run_id 留证。失败不降级；真实 Java、MCP、智汇、联网与模拟结果分列，未授权标未验证。
- [ ] 8.4 隔离演练切换与回退：停止新链受理，在途保留执行归属和原快照，旧链仅处理兼容作业；不双推进、不删历史。核对回执和旧摘要，91 环境另行授权。
- [ ] 8.5 运行 `uv run --frozen ruff check app tests`、`uv run --frozen pytest -q -rs`；在不含演示服务目录的隔离副本测试核心导入。仓库根运行 `openspec validate jf-agent-pipeline-demo --strict` 和 `git diff --check`。汇总真实命令、结果、跳过、运行号和阻塞项，失败未解不切换。
