# jf-agent-pipeline-demo｜任务清单

说明：按 `design.md` 的模块与决策拆分，每项完成后有可运行的测试或校验命令；所有新测试位于 `backend/tests/test_*.py`，先红后绿。

## 1. 配置与数据库地基

- [ ] 1.1 新增 `backend/config/application.yaml` 与 `core/config.py`：分组（app/database/queue/mcp/business/resources/logging/features）、pydantic 类型校验、`JUDGMENT_*` 环境覆盖、`env:NAME` 凭证引用解析，缺项直接报错
- [ ] 1.2 新增 `core/tables.py` 与 `core/db.py`：schema `phase2` 六张配置表（model、agent、agent_version、capability、capability_version、flow_definition）与 flow_run、flow_job、flow_wait、run_event、dry_draft 运行表，建库初始化函数
- [ ] 1.3 实现 `core/flow_graph.py:validate_flow_graph`：节点类型与引用、同租户、入口、可达性、终点、多入边必须 `join: "all"`、条件/规则名必须已注册、拒绝环与重复边
- [ ] 1.4 实现 `core/seed.py:seed_demo` 与 `publish_flow`：模型、Agent 版本、能力、流程 v1 的合成种子；重复导入不重复写、不覆盖已发布行；发布新版本生成递增版本号
- [ ] 1.5 实现 `core/snapshot.py:build_snapshot` 与 `snapshot_digest`：按租户解析最新已发布或指定版本流程并冻结模型/Agent/Skill/能力快照；跨租户、缺失模型、非法图在调用前抛 `ConfigError`

## 2. Skill 与工具装配

- [ ] 2.1 实现 `skills/resolver.py:resolve_skill` 与演示 Skill 文件 `skills/judgment-demo/SKILL.md`、`skills/corn-analysis-demo/SKILL.md`：只接受相对目录键，解析根为包内 `skills/` 不依赖 cwd，拒绝绝对路径、`..`、符号链接逃逸、缺失文件、未授权资源
- [ ] 2.2 实现 `tools/registry.py:TOOL_BUILDERS` 与本地工具：`calculator`（受限子集）、`indicator_search`、`indicator_query`（离线合成 C51=2380 元/吨并标 `SYNTHETIC`）；未知注册名在装配前拒绝
- [ ] 2.3 实现 `demo/local_mcp_server/` 本地测试 MCP 服务（25 个测试工具）与 `tools/mcp_client.py:McpClient`：Streamable HTTP JSON-RPC、initialize(2025-03-26)/initialized/tools/list/tools/call、60 秒超时、Bearer 来自环境引用、超时/认证/业务错误分类且不泄露头与密钥
- [ ] 2.4 实现 `tools/authz.py:intersect_tools` 与 `require_tool_allowed`：25 项发现 / 23 项白名单夹具下分别报告 `missing_in_service` 与 `unauthorized_discovered`；市场角色与数据角色只得到各自交集；调用前复核，撤销后拒绝
- [ ] 2.5 实现 `models/registry.py:build_model` 与 `models/offline.py:OfflineModel`：默认离线模型不联网、不读密钥；真实模型仅当 `features.allow_real_model=true` 且模型已授权且调用者获授权时可用，端点只来自环境变量

## 3. 智能体装配与校验

- [ ] 3.1 实现 `agents/factory.py:build_agent`：仅 AGENT 节点按快照创建 Agno `Agent`，绑定已解析 Skill 与 `registry ∩ 授权` 工具；配置不得提供任意命令/代码；记录挂载信息
- [ ] 3.2 实现 `validators/contracts.py:validate_node_output` 与 `validators/mapping.py:check_write_fields`：严格 Pydantic 契约（extra=forbid, strict）、字段白名单与类型校验
- [ ] 3.3 实现 `observability/redact.py:redact` 与 `observability/events.py:emit_event`：掩码 Authorization/api_key/token/secret/password/cookie，字符串截断为前 32 字节+长度，事件写 `run_event`，不记录模型内部推理原文

## 4. 业务服务与回填

- [ ] 4.1 实现 `demo/business_service/` 骨架、初始化脚本、鉴权与只读接口：独立进程只绑 127.0.0.1:18090、令牌映射 `(tenant, user, roles)`、租户不接受请求体指定、`READ_EVENT`、`READ_BASELINE`（任务与事件预览两种入口）、`READ_FORM` 八组字段、`CREATE_TASK` 按 `(tenant, event_id, business_version)` 幂等、禁用正式发布接口
- [ ] 4.2 实现 `WRITE_ANALYSIS`：同事务校验身份/租户、任务版本、单元归属、字段白名单与类型；`write_receipt` 同键同值返回原回执且只写一次、同键异值 409、部分非法整次拒绝且不产生成功回执
- [ ] 4.3 实现 `tools/business_http.py:BusinessHttpClient`：只发固定操作枚举与字段白名单，不接受表名/列名/SQL；写入成功后必须 `READ_FORM` 独立回读一致，回读缺失/异值/超时判失败，不把请求回显当成功
- [ ] 4.4 实现 `runtime/dryrun.py:DryRunSink`：拟写状态按 `(tenant_id, run_id)` 隔离写入 `dry_draft`；保留相同权限与字段校验；业务写请求计数为零；与其他运行不可见；输出拟写差异

## 5. 流程执行引擎

- [ ] 5.1 实现 `workflows/conditions.py:CONDITIONS` 与 `workflows/rules.py:RULES`：`related`、`confidence_gte`、`confidence_lt`、`decision` 与 `release_decision`、`ensure_task`、`read_baseline`、`build_assignment_plan`、`assemble_forms`、`finalize_handoff` 等确定性函数，不使用表达式求值
- [ ] 5.2 实现 `runtime/executor.py:NodeExecutor`：AGENT 调 Agno Agent 并校验输出，FUNCTION 调注册规则，HUMAN 只创建等待点；节点输出非法或异常即失败，阻断必需后继
- [ ] 5.3 实现 `runtime/queue.py:JobQueue`：入队去重（`(run_id, unit_key)` 唯一）、并发上限默认 4 的 `FOR UPDATE SKIP LOCKED` 领取、attempts 计数、30 秒租约、确定性幂等键哈希、状态条件更新与重复通知幂等
- [ ] 5.4 实现 `runtime/engine.py:start_run`/`advance_run`/`on_job_done`：按快照推进节点、条件分支、并行 `join: "all"`、`fan_out: "units"` 动态分派；不相关提前结束且迟到结果不触发后继；`joined_at IS NULL` 条件更新保证只汇合一次；必需单元失败禁止出卡
- [ ] 5.5 实现 `runtime/waits.py:submit_decision` 与 `runtime/dispatch.py:register_reports`：等待点持久化不占 Worker；重启后按原快照恢复；重复决定 no-op、冲突/越权决定不改状态；无人报到保持等待，报到后按分配计划派发且不重做底数与拆题
- [ ] 5.6 实现 `runtime/recovery.py`（租约过期重领、`rerun_failed_units` 只重排失败单元且沿用幂等键）与 `runtime/worker.py`（`--once` 单步执行，便于模拟提交后确认前退出与重启）

## 6. 演示入口与追踪

- [ ] 6.1 实现 `auth/context.py` 与 `api/routes.py`，并在 `main.py` 挂载路由：`POST /demo/runs`（事件、流程版本、模型、场景、语言、执行/dry-run）、`GET /demo/runs/{run_id}`、`POST /demo/runs/{run_id}/waits/{wait_id}/decision`、`POST /demo/runs/{run_id}/reports`；按租户过滤、跨租户 404 不泄露、只读用户恢复 403 并记审计；保留 AgentOS 与库存 Workflow
- [ ] 6.2 实现 `web/index.html` 本地演示页：按 `run_id` 展示实际节点状态、候选下一步、分支依据、并行单元（题号/分析师/单元号/尝试次数/耗时/汇合进度）、挂载与实际使用的模型/Skill/工具/MCP、脱敏输入输出、回读差异与拟写差异、错误与受阻后继；状态全部来自后端接口，不用定时动画推进

## 7. 回归与约定核验

- [ ] 7.1 场景 A 主链端到端测试 `backend/tests/test_pipeline_main_chain.py`：判别与图谱并行汇合、95 放行、建任务/取底数/拆题/报到、动态并行分析、八组表单回读一致、交叉出卡/核对/定稿交接，且 `handoff_status` 不是发布
- [ ] 7.2 场景 B/C 测试：重复种子与发布新版本后新运行用新版本、在途/恢复沿用旧快照；越权租户/工具/Skill 路径/字段被拦截；不相关提前结束、置信度 40 人工等待与拒审取消、无人报到暂停后恢复不重跑上游、dry-run 业务写为 0 且回读不变
- [ ] 7.3 场景 D 测试：并发上限 4 与 100 个排队任务终态齐备；第 12 个独立单元业务提交后、队列确认前退出，重启等待租约过期只重试该单元，12 份结果可独立回读且只汇合一次；并发/乱序重复通知不重复汇合
- [ ] 7.4 隐性约定回归（`docs/architecture/implicit-contracts.md`）：completed 不显示为已发布、缺失/异常数据不进入草稿步骤、关键节点异常为 fail、拒审为 cancel、无正式发布接口、全部数据来自本地合成库的用例断言
- [ ] 7.5 移除 `demo/business_service/` 后核心包仍可导入并可跑通不依赖该目录的测试；运行 `uv run --frozen ruff check app tests` 与 `uv run --frozen pytest` 全量通过，记录实际命令与结果
