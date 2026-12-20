# jf-agent-pipeline-demo｜技术设计

## Context

本仓库 `backend/app/judgment_agent/` 目前只有两个入口：

- `main.py` 用 `AgentOS(name="Judgment Demo", workflows=[workflow], telemetry=False)` 挂载库存 Workflow；
- `demo.py` 用 Agno 3.3.5 的 `Agent`、`DeepSeek`、`LocalSkills`、`CalculatorTools` 演示单 Agent。

`backend/pyproject.toml` 锁定 `agno[os,postgres]==3.3.5`、`httpx`、`pydantic>=2`、`pydantic-settings`、`uvicorn`，Python `>=3.13,<3.14`；`backend/uv.lock` 已含 `fastapi 0.168.3`、`sqlalchemy 2.1.10`、`psycopg 3.3.10`、`psycopg-binary`、`pyyaml 6.0.5`、`pytest-asyncio 1.5.0`，**本期不新增三方包**。`backend/config/`、`backend/evaluations/` 目前只有 `.gitkeep`；`demo/` 目录尚不存在；`backend/app/judgment_agent/` 下 `core/ models/ agents/ skills/ tools/ validators/ runtime/ workflows/ observability/ auth/` 均为空包（仅 `__init__.py`）。

本次实现范围以 `explore.md` v1.3、`proposal.md` 与 4 份 `specs/*/spec.md` 为准：在 `judgment_agent` 现有分层内扩展配置驱动的研判基座，新增独立 `demo/business_service/`，保留 `inventory` Workflow 与 `demo.py` 行为不变。

### 规模与固定数字（取自规格/探索，不是估算）

| 项 | 取值 | 出处 |
| --- | --- | --- |
| 持久队列并发上限 | 4 | FLOW-03 |
| 积压验证任务数 | 100 | FLOW-03 |
| 独立分析单元数（崩溃场景） | 12（第 12 个提交后、队列确认前退出） | FLOW-03、场景 D |
| 表单分组 | 8 组（评价允许空列表，但不能缺组） | BIZ-02 |
| MCP 工具发现/白名单 | 25 项发现 / 23 项白名单 | CFG-03、explore v1.3 |
| MCP 超时 | 60 秒 | explore v1.3 |
| 置信度阈值 | 80（样例 95 放行、40 等待人工） | FLOW-01 |
| 模型超时 | 60 秒（沿用 `demo.py`） | `demo.py:26` |
| 演示事件与数据 | `EVT-CORN-001`，C51=2380 元/吨，到港量环比 -12% | explore v1.3、BIZ-01 |

## Goals / Non-Goals

**Goals:**

- 由 PostgreSQL 中的版本化配置决定流程下一步、角色 Agent 的模型/Skill/工具及取数与回填；改合法流程边不改 Python。
- 主链可复现：事件 → 判别/图谱并行 → 初判 → 放行 → 建任务 → 取底数 → 拆题 → 报到 → 动态并行分析 → 八组表单回读一致 → 交叉出卡/核对/修改 → 定稿交接（不做报告生成与正式发布）。
- 场景 B/C/D 可验证：配置切换与隔离、分支与人工等待/试运行、故障与第 12 单元恢复。
- 所有运行状态可从后端按 `run_id` 还原，页面与接口不展示密钥或内部推理。

**Non-Goals:**

- 不替代 Java 业务服务的权限、事务、正式发布；不接真实业务库。
- 不建设生产配置后台、分布式抢占、多租户鉴权平台（UAP）、自主多 Agent Team 协作。
- 不引入 DeerFlow、Redis、Langfuse、pgvector；不改 `inventory` 示例与 `demo.py` 的默认行为。
- 不在本变更内做真实 `data-search-mcp` / 付费模型 / 客户接口联调（需另行授权）。

## Decisions

### D1 两层配置：部署文件管环境参数，数据库管版本化定义

- **部署文件**：`backend/config/application.yaml`，分组：`app`、`database`、`queue`、`mcp`、`business`、`resources`、`logging`、`features`。`core/config.py` 用 pydantic-settings 加载并做类型校验，支持 `JUDGMENT_*` 环境变量覆盖；凭证只写引用名（如 `DEEPSEEK_API_KEY`、`DATA_SEARCH_MCP_TOKEN`），由 `resolve_secret_ref("env:NAME")` 在调用时读环境，缺失即报错，不落库、不进日志。
- **数据库配置表**（schema `phase2`）：沿用基线五张表 `model`、`agent`、`agent_version`、`capability`、`capability_version`，新增 `flow_definition(tenant_id, flow_code, version, graph JSONB, status, sha256, created_at)`，主键 `(tenant_id, flow_code, version)`。**不建 `model_credential` 表**，凭证引用直接存 `model.credential_ref`（`env:NAME` 或 `NULL`）。
- **版本状态**：`status ∈ {draft, published, archived}`；`published` 行不可修改，`core/seed.py` 只做 `INSERT ... ON CONFLICT DO NOTHING`。
- **备选**：全放 YAML 文件（无法按租户版本化、切版本要重启改文件）——不采用；引入配置中心——超出演示范围——不采用。

### D2 流程定义是受限 JSONB 图，条件只允许注册名

- 图结构：`{"entry": "<node_id>", "nodes": [...], "edges": [...]}`。
  - 节点：`{"id", "type": "AGENT|FUNCTION|HUMAN", "agent"? , "function"?, "params"?, "join"?: "all", "fan_out"?: "units"}`。
  - 边：`{"from", "to", "condition"?: {"name": "<注册名>", "params": {...}}}`。
- 条件名只在 `workflows/conditions.py:CONDITIONS`（`related`、`confidence_gte`、`confidence_lt`、`decision`）里查找；规则名只在 `workflows/rules.py:RULES` 里查找。**禁止 `eval`/`exec`/任意 Python/任意 SQL**，未知名字在发布前校验失败。
- `core/flow_graph.py:validate_flow_graph(graph, *, known_agents, known_functions, known_conditions)` 校验：节点类型、引用存在且属于同租户、入口存在、至少一个终点、所有节点从入口可达且可到达某终点、多入边节点必须声明 `join: "all"`、重复节点/边、环（拒绝）。
- **备选**：把流程写成 Python 代码——改流程要改代码，违背范围——不采用；允许表达式字符串——注入风险——不采用。

### D3 运行启动时冻结快照；权限不冻结、调用前实时复核

- `core/snapshot.py:build_snapshot(session, *, tenant_id, flow_code, flow_version=None)` 解析并校验：流程定义（版本缺省取该租户该流程最新 `published`）、每个 AGENT 节点的 `agent_version`、模型（`model` 表同租户）、Skill 资源与能力版本。任何跨租户引用、缺失模型、不可达终点、未定义汇合目标都抛出 `ConfigError`，**在调用模型或业务写接口之前拒绝**，不回退到其他租户默认值。
- 快照存入 `flow_run.snapshot JSONB` 与 `snapshot_sha256`；`flow_run` 记录 `flow_code/flow_version/tenant_id/mode/status/event_id/language/state JSONB`。运行、等待恢复、重试只读快照。
- **不冻结权限**：工具调用、人工恢复、查询接口每次用当前租户/用户授权复核；快照不能恢复已撤销的权限（CFG-03）。
- **备选**：每次节点都读最新配置（在途运行会漂移）——不采用；权限也冻结（撤销不生效）——不采用。

### D4 统一执行器按节点类型分派，Agno 只负责 AGENT 节点

- `runtime/executor.py:NodeExecutor.execute_agent_node(node, payload)`：用 `agents/factory.py:build_agent(spec, ...)` 创建 Agno `Agent`（模型来自快照、Skill 走可信根解析、工具走注册表∩授权）。
- `execute_function_node(node, payload)`：调用 `workflows/rules.py:RULES[function]`，纯确定性函数，不调模型。
- `HUMAN` 节点不调模型也不占 Worker：落 `flow_wait` 行后返回；由恢复接口推进。
- 所有节点输出由 `validators/contracts.py` 的严格 Pydantic 模型校验（`extra="forbid", strict=True`）；失败即进入失败状态，关键结果缺失或格式错误不得进入草稿/后继。
- `main.py` 保留 `AgentOS(...).get_app()` 挂载方式，追加 FastAPI 路由（`api/routes.py`）。**不把固定编排说成 Team 自主委派**。
- **备选**：用 Agno `Workflow`/`Team` 重写主链——不满足持久等待、动态分派、单元级重试与汇合语义——不采用。

### D5 持久队列、租约与单元级恢复基于 PostgreSQL

- 运行表（schema `phase2`）：`flow_run`、`flow_job`、`flow_wait`、`run_event`、`dry_draft`。
- `flow_job` 关键列：`job_id`、`run_id`、`node_id`、`unit_key`、`topic_no`、`analyst_id`、`task_version`、`status ∈ {queued, running, done, failed}`、`attempts`、`max_attempts`、`idempotency_key`、`payload JSONB`、`result JSONB`、`error JSONB`、`leased_until`。唯一约束 `(run_id, unit_key)` 保证同一逻辑单元只入队一次。
- `idempotency_key = sha256(f"{tenant_id}|{task_version}|{unit_key}|WRITE_ANALYSIS")`：重试、崩溃恢复、重跑都不改键。
- 领取：`runtime/queue.py:JobQueue.claim()` 在事务内先数当前 `status='running' AND leased_until > now()` 的作业数，额度 = `queue.max_concurrent_units - 活跃数`；用 `SELECT ... ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 额度` 领取，置 `running`、`attempts+1`、`leased_until = now() + lease_seconds`（默认 30 秒）。并发上限默认 4。
- 完成：`complete(job_id, result)` 用 `status='running'` 条件更新防重复；重复通知（`status='done'`）直接幂等返回。失败：`attempts >= max_attempts`（默认 3）→ `failed`，否则回到 `queued` 等租约/下次领取。
- 崩溃恢复：Worker 在第 12 个单元业务提交后、队列确认前退出 → 租约过期后该作业被重新领取，用同一幂等键重发 `WRITE_ANALYSIS`，业务服务返回原回执；`recovery.py:rerun_failed_units(run_id)` 只重排 `failed` 单元（同幂等键，attempts 归零）。
- **备选**：Redis/Celery/RQ——不在锁定依赖内——不采用；进程内队列——重启丢任务，不满足 FLOW-03——不采用。

### D6 动态分派、汇合只触发一次、人工等待

- 逻辑单元 `unit_key = f"{task_version}:{topic_no}:{analyst_id}"`；`fan_out: "units"` 的 AGENT 节点按 `build_assignment_plan` 输出的 `units` 逐个建 `flow_job`，单元里的 `agent` 必须是快照内已授权的 agent code。
- 汇合：节点完成后 `engine.advance_run` 在 `SELECT ... FOR UPDATE` 锁定 `flow_run` 后，用 `flow_run.state` 的 `completed/fired_edges` 推进；`joined_at` 条件更新（`WHERE joined_at IS NULL`）保证汇合只发生一次；重复/乱序通知由 `(run_id, unit_key)` 与状态条件去重。
- 不相关提前结束：`classify` 的 `related=false` 边指向终点 `end_unrelated`，`advance_run` 将运行置终态后不再调度新节点，迟到的图谱结果不得触发建任务。
- 无人报到：`collect_reports` 为 `HUMAN` 等待点（`kind="report"`），无报到时保持 `waiting`，不是空集合汇合；`dispatch.py:register_reports` 收到报到后生成并保存分配计划再派发，不重做底数与拆题。
- 人工决定幂等：`waits.py:submit_decision` 校验租户/角色/阶段；重复同一决定为 no-op；冲突决定或越权决定不得改变状态并记录审计事件。
- **备选**：固定分析师名单——违反“不预设固定人数”——不采用。

### D7 Skill 与工具只按可信相对键和注册名装配

- `skills/resolver.py:resolve_skill(key, *, allowed=None, root=None)`：`key` 必须匹配 `^[a-z0-9][a-z0-9-]*$`；`root` 缺省 `Path(__file__).resolve().parent`（即 `judgment_agent/skills`，不依赖 cwd）；解析后要求 `is_relative_to(root.resolve())`（拦截 `..` 与符号链接逃逸）、`SKILL.md` 存在且非空；`allowed` 非空时还需在授权资源集合内。
- 能力表存相对键（如 `corn-analysis-demo`），不存绝对路径。
- `tools/registry.py:TOOL_BUILDERS` 是名字 → 构建函数的唯一注册表；配置只能引用已注册名字，未知名字在配置校验阶段拒绝；不执行配置提供的任意启动命令或路径。
- 本期注册工具：`calculator`（Agno `CalculatorTools` 受限子集）、`indicator_search`、`indicator_query`（离线合成数据，返回 JSON 字符串并带 `source: SYNTHETIC`）、`data_search_mcp`（见 D8）、`business_http`（见 D10）。

### D8 MCP：按租户/用户隔离实例，权限取交集，调用前复核

- `tools/mcp_client.py:McpClient(endpoint, token, timeout=60.0)` 实现 Streamable HTTP JSON-RPC：`initialize`（`protocolVersion: "2025-03-26"`）→ `notifications/initialized`（期望 202）→ `tools/list` → `tools/call`；`Authorization: Bearer <token>`（token 来自 `env:` 引用）；错误分为 `McpTimeout`、`McpAuthError`、`McpBusinessError`，不打印请求头/密钥。
- `tools/authz.py:intersect_tools(discovered, whitelist, agent_scope, tenant_grant, user_grant) -> AuthzResult(allowed, missing_in_service, unauthorized_discovered)`：`allowed = 发现 ∩ 白名单 ∩ Agent 范围 ∩ 租户授权 ∩ 用户授权`；白名单有而服务未发现记为 `missing_in_service`，服务发现但未授权记为 `unauthorized_discovered`，两者分开报告，不按数量推断名称。
- 客户端实例按 `(tenant_id, user_id, endpoint, credential_ref)` 缓存，不跨租户/凭证共享。
- 调用前用当前授权再查一次 `require_tool_allowed`；权限不可判定或已撤销 → 在发出远端请求前拒绝并记录脱敏事件。
- 真实服务超时/认证/业务错误 → 标明来源与失败，**不静默回退到合成结果**；必需底数缺失 → 阻断拆题。
- 本地测试服务：`demo/local_mcp_server/` 单独进程、回环地址，提供 25 个测试工具（其中 2 个不在 23 项白名单内）用于“发现-白名单-角色-授权”交集验证。真实 `data-search-mcp` 联调另行授权。

### D9 默认离线模型；真实模型必须显式授权

- `models/registry.py:build_model(spec, config)`：`provider == "offline"` → `models/offline.py:OfflineModel`（Agno `Model` 适配器，按角色返回固定/合成的 JSON 输出，不联网、不读密钥）；`provider == "deepseek"` → 复用 `demo.py` 的 `DeepSeek(id=model_id, base_url=os.environ[base_url_env], api_key=resolve_secret_ref(ref), timeout=60, max_retries=0)`，且必须同时满足 `features.allow_real_model=true`、模型行 `authorized=true`、调用者具备授权，否则在调用前拒绝。
- 端点地址只来自环境变量，**不接受页面或请求参数指定**。离线与真实调用的来源在事件里标明。
- 备选：默认真实模型——离线/CI 无法验收——不采用；测试里 monkeypatch 模型——不能证明真实 Agno 路径——不采用。

### D10 独立业务服务：枚举操作 + 幂等回执 + 独立回读

- 目录 `demo/business_service/`，独立进程 `uvicorn`，只绑 `127.0.0.1:18090`；独立连接串环境变量 `JUDGMENT_BUSINESS_DSN`（schema `mock_business`，独立角色）。基座**不 import** 该目录任何模块，只经 HTTP 调用。
- 鉴权：`Authorization: Bearer <DEMO_BUSINESS_TOKEN>`；令牌在服务端映射到 `(tenant_id, user_id, roles)`，**租户不接受请求体指定**。
- 接口（全部为固定操作枚举，无表名/列名/SQL 参数）：

| 操作 | 方法与路径 | 说明 |
| --- | --- | --- |
| `READ_EVENT` | `GET /demo/events/{event_id}` | 标题、品种、分类、描述、版本；未知事件 404 分类错误 |
| `READ_BASELINE` | `GET /demo/tasks/{task_id}/inputs` | 快照截止时间、指标清单、拆题上限 |
| `READ_BASELINE`（试运行预览） | `GET /demo/events/{event_id}/baseline` | 无任务只读预览，供 dry-run 取底数，不建任务 |
| `CREATE_TASK` | `POST /demo/tasks` | 按 `(tenant, event_id, business_version)` 幂等创建或取得同一任务，返回 `task_id` |
| `WRITE_ANALYSIS` | `POST /demo/field-updates` | 任务、业务版本、单元、字段集、幂等键 |
| `READ_FORM` | `GET /demo/tasks/{task_id}/form` | 八组字段：`event`、`snapshot`、`task`、`topics`、`analyst_plan`、`analyst_results`、`dispatch_log`、`evaluation`（可为空列表，不可缺组） |

- `WRITE_ANALYSIS` 在**同一事务**内校验身份/租户、任务版本、单元归属、字段白名单与类型，写 `mock_business.write_receipt(idempotency_key PK, request_hash, response JSONB)` 与业务字段：同键同哈希返回原回执且只写一次；同键异哈希返回 409 冲突；任一非法字段或版本过期整次拒绝（422/409），已存值不变、不产生成功回执。
- 基座侧 `tools/business_http.py:BusinessHttpClient` 实现固定操作枚举与字段白名单；写成功不算完成，必须 `READ_FORM` 独立回读一致才算成功（写接口回显不能当证据）。
- 不提供正式发布/交接写接口；`handoff` 只在运行状态里记录。
- **备选**：进程内 mock 或共库访问——违反独立进程/独立账号与“删目录核心包仍可导入”——不采用。

### D11 试运行（dry-run）使用隔离拟写状态

- `runtime/dryrun.py` 定义 `WriteSink` 协议；`tools/business_http.py:BusinessHttpClient` 是实写实现，`runtime/dryrun.py:DryRunSink` 把“拟建任务/拟写字段”写入 `phase2.dry_draft(tenant_id, run_id, draft_key, payload)`，按 `(tenant_id, run_id)` 严格隔离。
- 试运行保留同样的权限与字段校验；不发送 `POST /demo/tasks`、`POST /demo/field-updates`、交接或发布等任何业务写请求。`READ_FORM` 类读取把业务已存表单与本次拟写合并，标记 `persisted=false` 并计算拟写差异。
- 无任务事件试运行：`ensure_task` 返回确定性拟建任务 id 并落 `dry_draft`；`READ_BASELINE` 走只读预览接口 `GET /demo/events/{event_id}/baseline`，不创建任务。
- **备选**：试运行也写真实业务表再回滚——不满足“业务写请求计数为零、独立回读不变”——不采用。

### D12 追踪 API 与本地演示页

- 路由前缀 `/demo`（`api/routes.py`，在 `main.py` 的 FastAPI app 上 `include_router`）：
  - `POST /demo/runs`：参数 `event_id`、`flow_code`、`flow_version?`、`model_code?`、`scenario?`、`language?`（`zh|en`）、`mode`（`execute|dry-run`）；返回 `run_id`。
  - `GET /demo/runs/{run_id}`：返回运行状态（`created|running|waiting|completed|failed|cancelled`）、节点状态（未执行/运行中/等待/跳过/失败/完成）、当前节点与候选下一步、分支依据、并行单元（题号、分析师、单元号、尝试次数、耗时、汇合进度）、实际挂载与使用的模型/Skill/工具/MCP、脱敏输入输出、HTTP 回执、回读差异/拟写差异、错误类别与受阻后继、`handoff_status`（与框架终态分开）。
  - `POST /demo/runs/{run_id}/waits/{wait_id}/decision`：人工放行/拒绝；`POST /demo/runs/{run_id}/reports`：分析师报到。
  - `GET /demo/ui`：返回 `web/index.html` 静态页（原生 HTML+JS，无构建步骤），页面只渲染后端返回的状态，不用定时动画推进状态。
- 身份上下文：`auth/context.py:resolve_actor(request)` 从本地令牌映射 `(tenant_id, user_id, role)`（`operator|viewer`）；查询按租户过滤，跨租户返回 404 且不泄露详情；只读用户恢复等待 → 403 + 审计事件。
- 脱敏：`observability/redact.py:redact(value)` 掩码 `Authorization`、`api_key`、`token`、`secret`、`password`、`cookie` 字段，字符串截断为“前 32 字节 + 长度”，不落模型内部推理原文；事件写 `run_event`。
- 所有调用（模型、Skill 读取、工具、MCP、HTTP）都产生 `run_event`，页面以“挂载”与“实际使用”两组字段展示。

### D13 隐性约定（docs/architecture/implicit-contracts.md）的兼容处理

| 约定 | 本设计的处理 |
| --- | --- |
| 运行 completed 不是发布许可 | `flow_run.status` 与 `handoff_status` 分字段；无发布接口；页面 completed 不显示为已发布 |
| 缺失或异常数据禁止进入草稿步骤 | 节点输出校验失败/必需底数缺失 → 该节点或单元 `failed`，后继 `blocked`，不生成草稿/出卡 |
| 关键节点异常 fail、拒审 cancel | 执行器失败策略 `fail`；人工 `reject` → 运行 `cancelled` |
| 权限/事务/正式发布归 Java 业务服务 | 演示只做本地令牌与租户校验；`demo/business_service` 仅模拟；不提供正式发布接口 |
| 演示仅用本地模拟数据 | 全部种子与业务数据为合成样例，库为本机隔离库，不接业务库 |
| 变更字段、状态、默认值前需更新设计和回归用例 | 任何字段/状态/默认值变更必须同步修改本设计并补 `backend/tests/` 回归用例 |

- 兼容边界：`inventory` Workflow、`demo.py` 接口与默认行为零改动；新增表全部在新 schema `phase2` / `mock_business`，不改既有表或默认值；删除 `demo/business_service/` 后 `judgment_agent` 仍可导入。

### D14 依赖与测试运行方式

- 不新增三方包：`FastAPI`、`SQLAlchemy`、`psycopg`、`PyYAML` 已在 `backend/uv.lock` 中；实现只用已锁定版本。
- 数据库访问用 SQLAlchemy 2.1 同步 `Session` + `psycopg` 3；FastAPI 路由声明为 `def`（线程池执行）；Worker 为同步循环，可 `python -m judgment_agent.runtime.worker --once` 单步执行。
- 测试：`backend/tests/test_*.py`；纯逻辑单测不依赖外部服务；需要 PostgreSQL 的集成测试用环境变量 `JUDGMENT_TEST_DSN` 指向隔离测试库，未设置时 `pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")` 明确跳过，不伪装通过。

## 架构图

```mermaid
flowchart LR
  subgraph Client[本地演示页 / API]
    UI[web/index.html]
  end
  subgraph Base[backend/app/judgment_agent]
    API[api/routes.py]
    CFG[core/config.py + flow_graph.py + snapshot.py + seed.py]
    ENG[runtime/engine.py + executor.py + queue.py + waits.py + dispatch.py + recovery.py + dryrun.py]
    AG[agents/factory.py]
    MOD[models/registry.py + offline.py]
    SK[skills/resolver.py]
    TL[tools/registry.py + mcp_client.py + authz.py + business_http.py]
    VAL[validators/contracts.py + mapping.py]
    OBS[observability/redact.py + events.py]
  end
  subgraph Data[PostgreSQL judgment]
    P2[(schema phase2)]
    MB[(schema mock_business)]
  end
  subgraph External[独立进程]
    BS[demo/business_service HTTP 127.0.0.1:18090]
    LM[demo/local_mcp_server 测试 MCP]
  end
  UI --> API --> ENG
  API --> CFG
  ENG --> AG --> MOD
  AG --> SK
  AG --> TL
  ENG --> VAL
  ENG --> OBS --> P2
  CFG --> P2
  ENG --> P2
  TL -->|HTTP 固定操作枚举| BS --> MB
  TL -->|Streamable HTTP JSON-RPC| LM
  TL -. 仅显式授权 .-> RealMCP[真实 data-search-mcp]
  MOD -. 仅显式授权 .-> RealLLM[真实模型]
```

## Risks / Trade-offs

| 风险 | 缓解 |
| --- | --- |
| 本地无 PostgreSQL 导致无法验收 | `core/config.py` 启动时校验；集成测试用 `JUDGMENT_TEST_DSN` 显式跳过；纯逻辑单测不依赖 DB |
| 崩溃恢复窗口的语义错误（重复写/漏写） | 幂等键确定性生成；`write_receipt` 唯一键 + 请求哈希；`flow_job` `(run_id, unit_key)` 唯一 + 状态条件更新；用假时钟测试租约过期 |
| Agno 3.3.5 自定义离线模型接口不稳定 | 离线模型放在 `models/offline.py` 单点适配；Agent 构造集中在 `agents/factory.py`；对外只暴露 `build_model`/`build_agent` |
| 真实 `data-search-mcp` 工具名未知（25 项未逐项核对） | 本地 stub 固定 25 项夹具；交集与报告逻辑与真实服务解耦；真实联调另行授权 |
| 动态分派/汇合竞态（重复通知、乱序） | 全部状态转移走 `flow_run` 行锁 + 条件 UPDATE + 唯一约束；`joined_at WHERE IS NULL` 保证只汇合一次 |
| dry-run 与实写行为漂移 | 共用同一校验器与字段白名单，仅替换 `WriteSink` 实现；对比测试断言写请求计数为 0、业务回读不变 |
| 演示页扩大为前端工程 | 只做单文件原生页面，数据全部来自后端接口；不引入构建链 |

## Migration Plan

1. `backend/uv sync --frozen`（依赖已在 lock 内，不新增包）。
2. 配置：新增 `backend/config/application.yaml`，用环境变量提供 `JUDGMENT_DATABASE_DSN`、`JUDGMENT_BUSINESS_DSN`、`DEMO_BUSINESS_TOKEN`、`DATA_SEARCH_MCP_ENDPOINT`、`DATA_SEARCH_MCP_TOKEN`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_API_KEY`。
3. 初始化隔离库 `judgment`：`core/db.py:create_schema` 建 `phase2` 表；`core/seed.py:seed_demo` 重复执行幂等。
4. 启动：业务服务 `uvicorn demo.business_service.app:app --host 127.0.0.1 --port 18090`；本地 MCP 测试服务 `python -m demo.local_mcp_server`；主服务 `uvicorn judgment_agent.main:app`（保留 AgentOS 挂载）。
5. 验收后回退：本期只新增 schema 与目录；回退执行 `git revert` 对应提交并 `DROP SCHEMA phase2, mock_business CASCADE`（仅演示库）；无存量数据迁移。

## Open Questions

- 真实 `data-search-mcp` 25 个工具名称与 23 项白名单的逐项核对，待另行授权联调时补齐；不影响本期本地 stub 验收。
- 一期 `ZhihuiIndicatorClient` 是否即业务所称“智慧产研”，待有权限访问时核对；本期指标工具用离线合成实现同一接口契约。
- 是否引入 `model_credential` 凭证目录表：本期明确**不建**，以 `model.credential_ref` 存环境变量引用；后续需要数据库托管凭证时另立变更。
