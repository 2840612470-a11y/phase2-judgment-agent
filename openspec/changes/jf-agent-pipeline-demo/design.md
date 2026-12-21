# jf-agent-pipeline-demo｜技术设计

## Context

2026-12-21｜设计修订 v2，依据规格提交 `302c90e`。本文是目标，不是迁移完成报告。Python 3.13、Agno 3.3.5、AgentOS/FastAPI、Pydantic 2、PostgreSQL、SQLAlchemy、psycopg、httpx，沿用锁定依赖。首版单副本，100 个独立作业为积压测试，不代表生产吞吐或时延承诺。

基线研判链仍使用 `advance_run → flow_job → NodeExecutor`，已有模拟业务服务、分栏页面与库存示例。目标只建设配置、装配和企业适配，研判是验收流程；不将旧引擎包进 Workflow。以下 D1–D14 分别落实 CFG、FLOW、BIZ 和 UI 规格。

### 规模与固定数字（取自规格/探索，不是估算）

| 项 | 取值 | 出处 |
| --- | --- | --- |
| 持久队列并发上限 | 4 | FLOW-03 |
| 积压验证任务数 | 100 | FLOW-03 |
| 独立分析单元数（崩溃场景） | 13（提交第 12 个后、第 13 个启动前退出） | FLOW-03、场景 D |
| 表单分组 | 8 组（评价允许空列表，但不能缺组） | BIZ-02 |
| MCP 工具发现/白名单 | 25 项发现 / 23 项白名单 | CFG-03、explore v1.3 |
| MCP 超时 | 60 秒 | explore v1.3 |
| 置信度阈值 | 80（样例 95 放行、40 等待人工） | FLOW-01 |
| 模型超时 | 60 秒（仅旧示例基线，非联调默认值） | `demo.py:26` |
| 演示事件与数据 | `EVT-CORN-001`，到港量环比 -12%；C51 单位冲突见未决项 | explore v1.3、BIZ-01 |

## Goals / Non-Goals

**Goals:**

- 由 PostgreSQL 中的版本化配置决定流程下一步、角色 Agent 的模型/Skill/工具及取数与回填；调整合法嵌套结构不改 Python。
- 主链可复现：事件 → 判别/图谱并行 → 初判 → 放行 → 建任务 → 取底数 → 拆题 → 报到 → 动态并行分析 → 八组表单回读一致 → 交叉出卡/核对/修改 → 定稿交接（不做报告生成与正式发布）。
- 场景 B/C/D 可验证：配置切换与隔离、分支与人工等待/试运行、第 12 份提交后故障与第 13 单元补执行。
- 所有运行状态可从后端按 `run_id` 还原，页面与接口不展示密钥或内部推理。

**Non-Goals:**

- 不替代 Java 业务服务的权限、事务、正式发布；不接真实业务库。
- 不建设生产配置后台、分布式抢占、多租户鉴权平台（UAP）、自主多 Agent Team 协作。
- 不引入 DeerFlow、Redis、Langfuse、pgvector；不改 `inventory` 示例与 `demo.py` 的默认行为。
- 不在未授权环境外呼。授权模型联调与离线回归分开；客户 MCP 与业务接口单独授权。

## Decisions

### D1 两层配置：部署文件管环境参数，数据库管版本化定义

- **部署文件**：`backend/config/application.yaml`，分组：`app`、`database`、`queue`、`mcp`、`business`、`resources`、`logging`、`features`。`core/config.py` 用 pydantic-settings 加载并做类型校验，支持 `JUDGMENT_*` 环境变量覆盖；凭证只写引用名（如 `DEEPSEEK_API_KEY`、`DATA_SEARCH_MCP_TOKEN`），由 `resolve_secret_ref("env:NAME")` 在调用时读环境，缺失即报错，不落库、不进日志。
- `phase2` 七表：`model` 管模型版本和凭证引用，`agent / agent_version` 管角色及模型、Prompt、Skill、工具、Hooks 默认绑定，`capability / capability_version` 管复用能力、协议、参数与授权上限。以下双表只管流程；不增明文凭证表。七表增加 `remark text NULL`，种子写中文用途，不覆盖人工说明，不进提示词、执行参数或执行摘要。

### D2 编排双表：只描述原生步骤树（CFG-01、04）

| 表 | 键与目标字段 | 约束 |
|---|---|---|
| orchestration | 主键 tenant_id / flow_code / version；format_version smallint、flow_name text、options jsonb、status、sha256、created_at、published_at timestamptz、remark | 格式 1 保留原 entry/edges；格式 2 两列为空，options 仅含白名单 Workflow 参数、输入契约引用，不得重复存 steps |
| orchestration_node | 上述三键 + node_code；node_name text、node_type text、parent_code text、slot text、position integer、config jsonb、contract jsonb、remark | 复合外键指向主表及同租户同版本的父节点。根 parent_code 为空，slot=steps；子节点按父级、槽位、位置唯一 |

`node_code` 是稳定技术名，映射原生 name，普通 Step 同时固定 step_id；中文 node_name 只展示。结构取 Step、Steps、Condition、Router、Parallel、Loop。Step 无孩子；Condition 接 steps/else_steps，Router 接 choices，其余容器接 steps。多步路由选项用 Steps 分组。position 只决定同槽列表顺序，不串行化 Parallel。禁止空根、孤儿、环、跨版本父级、空必选分支、无上限循环和递归子流程。

| node_code | node_type | parent_code | slot | position | config 示例 |
|---|---|---|---|---:|---|
| prepare | Parallel | NULL | steps | 1 | `{}` |
| classify | Step | prepare | steps | 1 | `{"agent_id":"classifier"}` |
| graph_path | Step | prepare | steps | 2 | `{"agent_id":"graph_analyst"}` |

示例为局部结构。config 不嵌入子列表；按结构允许 `agent_id`、`team_id`、`executor_ref`、`evaluator`、`selector`、`end_condition` 等，Step 执行对象必须唯一。contract 保存输入来源、输出 Schema 引用、字段映射和授权上限，不传给原生构造器。资源编码在本次快照中唯一解析到具体版本；多版本同名必须使用不同别名。旧 handler_key 仅供格式 1。

发布前先做字段白名单、受信引用、签名、数据来源及可见性校验，分支输入不得依赖未执行路径。按槽位重建原生字典，用 `Workflow.from_dict(..., registry=..., strict=True)` 试装；不能无损反序列化的可信回调或子流程用原生构造器显式绑定，禁止动态执行源码。严格模式不能代替字段检查（Step.timeout 会被忽略）。对排序后的执行结构、参数、契约及引用规范化计算 sha256；在短事务中锁定草稿，复核摘要，整版发布，禁止覆盖旧版。

### D3 受理、冻结和授权（CFG-01、02、03、06）

1. 入口验证身份、事件归属和请求号。相同租户同请求号同内容返回原 run_id，异内容 409。仅当可信上下文不足时回调 Java 核验，仍无法验证则拒绝。先获取不可变业务规则版本，再用一致性读解析已发布配置和动态候选资源闭包。快照包含流程、模型、Prompt、规则、Skill 内容摘要、能力版本和契约，仅引用密钥。不可验证版本即拒绝。
2. `flow_run` 保存快照与摘要、运行归属、会话和投递状态。事务提交后用稳定 run_id 作为原生作业 ID，独立 session_id 隔离运行。投递结果未知先按原 ID 查询，确定不存在才补投；故障未明保持待核对，不另建队列。
3. Worker 领取原作业后调用 `resolve_component(component_type, component_id, scope=...)`（scope 可选）。项目回调按服务端分配的 component_id 映射到唯一运行快照，不依赖框架额外传入业务 run_id，核对租户与摘要，使用运行独享 Registry 重建原生组件。显式绑定 Workflow 会话库，不能假设反序列化函数的 db 参数已完成绑定。回调返回实例后，Worker 调用 `arun` 或 `acontinue_run`。续跑领取的是作业和续跑参数，不是会话内容；Workflow 从已绑定的存储加载原会话并核对等待点。每次访问复核实时权限，撤权即拒绝；业务取参不重新返回模型或 Prompt。

### D4 原生执行与调用契约（CFG-02、05；FLOW-01）

`QueueWorker → Workflow.arun / acontinue_run → Step`。模型自主选择只读 Tools；函数 Step 执行必需查询、提交和独立回读。相同 HTTP 能力可在不同入口绑定，但分别适配 StepInput/StepOutput、工具参数或布尔 evaluator。Hooks 做生命周期检查，普通返回 False 不能阻断；检查异常也不代替事务。结构化输出优先使用 Agent.output_schema，严格校验类型、范围、来源和字段权限后才能写入。

业务服务组织 01–03，03 空数组与调用失败分开；按事件编号、品种和版本建档，来源只作追溯，不作唯一键。08 作为事件理解候选按版本加载，校验数组顺序、条数和来源；仅剥离完整外层 JSON 围栏。相关性结论、置信度、相关性理由分别映射 related、confidence、reason，扩展字段独立保留。04 分类另取，不把 08 当走势初判。模型和 Prompt 不能选择授权或后继。

### D5 持久作业和恢复（FLOW-03、BIZ-02、UI-02）

Agno PostgreSQL 存储负责 Job、租约、会话及暂停恢复。`phase2.flow_run` 存业务关联，`flow_wait` 仅承载业务等待与决定，`run_event` 记审计，`dry_draft` 隔离拟写。新链不读写旧 flow_job 调度状态。首版在 flow_run 的运行状态中按 unit_key 保存计划、待写值、请求摘要及回执引用，用版本条件更新，冲突重读合并，不能整份覆盖并行结果。业务单元按租户、任务及版本、轮次、题号、分析师唯一，关联原作业而非单独领取。幂等键为规范化的租户、对象类型与编号、业务版本、单元、操作的摘要，不含 run_id 或尝试次数。写前持久化待写值和请求摘要，业务事务由 Java 持有，网络调用期间不持行锁。

| 恢复点 | 判定与动作 |
|---|---|
| 人工确认后失主 | 3.3.5 的 continue_job 只追加一次执行机会；租约到期且额度耗尽时显示 failed。授权恢复接口核验原作业、代次与失败原因后显式 requeue_job，记录操作者，拒绝并发重复申请。不得用新 run_id 绕过审批 |
| 模型返回，提交未知 | 先按键查回执。已提交则核版本和独立 GET；未提交且有待写值只重放原值。查不到服务、冲突或回读异常均阻断。确认未提交且结果不可复用才允许重算，计入实际调用 |
| 第 12 条提交后退出 | 13 个单元每批最多 4 个；先核 12 份回执再构造第 13 个 Agent。无工具单次推理样例必须核对模型入口 13 次、唯一结果 13 份、汇合一次，不承诺任意故障下模型恰好一次 |
| completed 但缺回执 | 保留原生状态，业务状态标阻断并列出缺失单元；禁止出卡。旧代次不得覆盖新状态，业务侧同键冲突拒绝 |

### D6 路由、人工和动态并行（FLOW-01、02）

- 判别与图谱用 Parallel，相关才等齐进入初判；不相关不建任务，晚到结果不再推进，不承诺原生并行立即取消其他分支。二态用 Condition；三态规则字典先校验 decision，再由 Router.selector 返回同名 choice。未知值报错，不依赖空路由自动终止。
- 三条 choice 分别输出规范化决定；顶层检查读取已校验的决定，不能把 Router 聚合输出直接当字符串。放行使用顶层无副作用检查 Step，绑定可信 `HumanReview.requires_output_review` 谓词，仅 needs_human 暂停。rejected 由顶层 StepOutput(stop=True) 明确终止，approved 免审。建任务前再查有效放行依据；缺等待记录、审核存储异常或分支状态不明均不得继续。嵌套审核曾未暂停，不作为默认路径。
- 决定接口校验租户、角色、原 run/session、等待点及版本，条件写入唯一决定；同值返回原结果、异值 409、越权 403。提交后按原始 StepRequirement 调用 continue_job，失败按原决定对账补送；拒审取消，恢复重入不得重复建任务。报到按题目覆盖和角色授权单独核实，无人或缺题继续等待；计划冻结后再恢复，不重做取数和拆题。
- 受信函数 Step 按冻结计划过滤已核实单元，分批构建原生子 Workflow + Parallel。QueueConfig.max_concurrency=4 限工作流作业，不是全局模型并发；单副本对分析调用共享 4 个许可，按批最大 4，另测 100 作业积压。齐备后按计划版本条件登记汇合，幂等交接；核对不通过最多改卡一次，复核仍失败不得交接。

### D7 Skill 与工具只按可信相对键和注册名装配

- `skills/resolver.py:resolve_skill(key, *, allowed=None, root=None)`：`key` 必须匹配 `^[a-z0-9][a-z0-9-]*$`；`root` 缺省 `Path(__file__).resolve().parent`（即 `judgment_agent/skills`，不依赖 cwd）；解析后要求 `is_relative_to(root.resolve())`（拦截 `..` 与符号链接逃逸）、`SKILL.md` 存在且非空；运行时必须传入明确授权集合，缺失或空集合均拒绝加载。
- 能力表存相对键（如 `corn-analysis-demo`），不存绝对路径。
- `tools/registry.py:TOOL_BUILDERS` 仅保留必要的受信协议构造映射，解析后绑定 Agno Registry；配置只能引用已注册名字，未知名字在配置校验阶段拒绝；不执行配置提供的任意启动命令或路径。
- 本期注册工具：`calculator`（Agno `CalculatorTools` 受限子集）、`indicator_search`、`indicator_query`（离线合成数据，返回 JSON 字符串并带 `source: SYNTHETIC`）、`data_search_mcp`（见 D8）、`business_http`（见 D10）。

### D8 MCP：按租户/用户隔离实例，权限取交集，调用前复核

- 目标优先核验原生 MCPTools 的协议和权限能力；现有 `tools/mcp_client.py:McpClient` 实现 Streamable HTTP JSON-RPC：`initialize`（`protocolVersion: "2025-03-26"`）→ `notifications/initialized`（期望 202）→ `tools/list` → `tools/call`；`Authorization: Bearer <token>`（token 来自 `env:` 引用）；错误分为 `McpTimeout`、`McpAuthError`、`McpBusinessError`，不打印请求头/密钥。
- `tools/authz.py:intersect_tools(discovered, whitelist, agent_scope, tenant_grant, user_grant) -> AuthzResult(allowed, missing_in_service, unauthorized_discovered)`：`allowed = 发现 ∩ 白名单 ∩ Agent 范围 ∩ 租户授权 ∩ 用户授权`；白名单有而服务未发现记为 `missing_in_service`，服务发现但未授权记为 `unauthorized_discovered`，两者分开报告，不按数量推断名称。
- 客户端实例按 `(tenant_id, user_id, endpoint, credential_ref)` 缓存，不跨租户/凭证共享。
- 调用前用当前授权再查一次 `require_tool_allowed`；权限不可判定或已撤销 → 在发出远端请求前拒绝并记录脱敏事件。
- 真实服务超时/认证/业务错误 → 标明来源与失败，**不静默回退到合成结果**；必需底数缺失 → 阻断拆题。
- 本地测试服务：`demo/local_mcp_server/` 单独进程、回环地址，提供 25 个测试工具（其中 2 个不在 23 项白名单内）用于“发现-白名单-角色-授权”交集验证。真实 `data-search-mcp` 联调另行授权。

### D9 授权联调与超时（UI-01）

真实联调默认 `qwen3.6-plus`，可选 `deepseek-v4-pro`。开关、配置授权、调用人权限和密钥均满足才调用服务端指定网关。缺失、超时、模型失败均显式报错，不切换到离线；CI 明确选用 OfflineModel。HTTP、模型、MCP 分别设置客户端期限，HumanReview.timeout 控制审核，QueueConfig.timeout_seconds 控制作业；禁止将其混作 Step 参数。停机等待小于租约宽限。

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

- 目标补充事件级写入 `EVENT_JUDGE_RESULT`、按键查询 `READ_RECEIPT` 和按事件版本独立回读；与任务级写入共用授权映射机制，不按角色分派。未配置操作不发写请求；已有预览宽表不能充当正式验收。GET 必须传业务版本并比对返回对象、版本、单元及字段。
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
  - `POST /demo/runs`：目标增加必填 `request_id`、`business_version`；参数 `event_id`、`flow_code`、`flow_version?`、`model_code?`、`scenario?`、`language?`（`zh|en`）、`mode`（`execute|dry-run`）；返回 `run_id`。
  - `GET /demo/runs/{run_id}`：返回运行状态（`created|running|waiting|completed|failed|cancelled`）、节点状态（未执行/运行中/等待/跳过/失败/完成）、当前节点与候选下一步、分支依据、并行单元（题号、分析师、单元号、尝试次数、耗时、汇合进度）、实际挂载与使用的模型/Skill/工具/MCP、脱敏输入输出、HTTP 回执、回读差异/拟写差异、错误类别与受阻后继、`handoff_status`（与框架终态分开）。
  - `POST /demo/runs/{run_id}/waits/{wait_id}/decision`：人工放行/拒绝；`POST /demo/runs/{run_id}/reports`：分析师报到。
  - `POST /demo/runs/{run_id}/requeue`（目标）：仅授权操作者对失败作业提交原因与预期尝试代次；状态冲突 409，未授权 403，受理 202，不等于完成。
  - `GET /demo/ui`：返回 `web/index.html` 静态页（原生 HTML+JS，无构建步骤），页面只渲染后端返回的状态，不用定时动画推进状态。
- 身份上下文：`auth/context.py:resolve_actor(request)` 从本地令牌映射 `(tenant_id, user_id, role)`（`operator|viewer`）；查询按租户过滤，跨租户返回 404 且不泄露详情；只读用户恢复等待 → 403 + 审计事件。
- 脱敏：`observability/redact.py:redact(value)` 掩码 `Authorization`、`api_key`、`token`、`secret`、`password`、`cookie` 字段，字符串截断为“前 32 字节 + 长度”，不落模型内部推理原文；事件写 `run_event`。
- 所有调用（模型、Skill 读取、工具、MCP、HTTP）都产生 `run_event`，页面以“挂载”与“实际使用”两组字段展示。

### D13 隐性约定（docs/architecture/implicit-contracts.md）的兼容处理

| 约定 | 本设计的处理 |
| --- | --- |
| 运行 completed 不是发布许可 | `flow_run.status` 与 `handoff_status` 分字段；无发布接口；页面 completed 不显示为已发布 |
| 缺失或异常数据禁止进入草稿步骤 | 节点输出校验失败/必需底数缺失 → 该节点或单元 `failed`，后继 `blocked`，不生成草稿/出卡 |
| 关键节点异常 fail、拒审 cancel | 关键步骤失败阻断，单独核实业务状态；人工 `reject` → 运行 `cancelled` |
| 权限/事务/正式发布归 Java 业务服务 | 演示只做本地令牌与租户校验；`demo/business_service` 仅模拟；不提供正式发布接口 |
| 演示仅用本地模拟数据 | 全部种子与业务数据为合成样例，库为本机隔离库，不接业务库 |
| 变更字段、状态、默认值前需更新设计和回归用例 | 任何字段/状态/默认值变更必须同步修改本设计并补 `backend/tests/` 回归用例 |

- 兼容边界：`inventory` Workflow、`demo.py` 接口与默认行为零改动；既有表按下述兼容迁移；删除 `demo/business_service/` 后 `judgment_agent` 仍可导入。

### D14 依赖与测试运行方式

- 不新增三方包：`FastAPI`、`SQLAlchemy`、`psycopg`、`PyYAML` 已在 `backend/uv.lock` 中；实现只用已锁定版本。
- 数据库访问用 SQLAlchemy 2.1 同步 `Session` + `psycopg` 3；FastAPI 路由声明为 `def`（线程池执行）；QueueWorker 在异步生命周期启动、停止，阻塞调用隔离，不在每步新建事件循环。
- 测试：`backend/tests/test_*.py`；纯逻辑单测不依赖外部服务；需要 PostgreSQL 的集成测试用环境变量 `JUDGMENT_TEST_DSN` 指向隔离测试库，未设置时 `pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")` 明确跳过，不伪装通过。

## 架构图

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontSize":"22px","fontFamily":"Microsoft YaHei, sans-serif","lineColor":"#526985","edgeLabelBackground":"#ffffff"},"flowchart":{"curve":"basis","nodeSpacing":48,"rankSpacing":62,"wrappingWidth":470}}}%%
flowchart TB
  classDef core fill:#eaf3ff,stroke:#487dbe,color:#173e71,stroke-width:2px
  classDef service fill:#e7f7f0,stroke:#399378,color:#155f4e
  classDef data fill:#f2f5f9,stroke:#8194ab,color:#334963
  classDef source fill:#f5f1ff,stroke:#9582c1,color:#493d79
  T["<b>触发来源</b><br/><small>定时任务 · 业务事件 · 人工操作</small>"]:::source
  J["<b>Java 业务服务</b><br/><small>业务规则 · 数据权限 · 事务与回执</small>"]:::service
  subgraph BASE["<b>Agno 智能体基座</b><br/><small>AgentOS 服务入口</small>"]
    direction TB
    Q["<b>任务队列</b><br/><small>Durable Queue · QueueWorker</small>"]:::core
    W["<b>Workflow</b><br/><small>动态装配 · 流程编排 · 执行控制</small>"]:::core
    A["<b>Agent</b><br/><small>单智能体执行 · 多智能体 Team＊协作</small>"]:::core
    F["<b>Native Steps</b><br/><small>原生步骤与控制：函数、条件、路由、并行、循环与人审</small>"]:::core
    Q -->|触发装配，启动或恢复| W
    W -.->|返回实例，执行后返回状态| Q
    W -->|Step 调用 Agent 或 Team| A
    A -.->|返回结论与依据| W
    W -->|执行函数或控制步骤| F
    F -.->|返回步骤结果或分支状态| W
  end
  B[("<b>PG 业务库</b><br/><small>业务对象 · 规则版本 · 字段数据 · 回执</small>")]:::data
  P[("<b>PG 智能体配置库</b><br/><small>编排与资源配置 · 快照 · 作业 · 会话</small>")]:::data
  X["<b>外部能力</b><br/><small>模型服务 · MCP · 联网检索 · 以 Tools 封装的插件</small>"]:::service
  T -->|发起业务请求| J
  J -.->|受理状态| T
  J -->|经接口提交事件或审核决定| Q
  Q -.->|运行编号与受理状态| J
  J -->|查询或事务写入| B
  B -.->|数据与回执| J
  Q -->|接口冻结并投递 · Worker 领取与确认| P
  P -.->|作业与租约状态| Q
  W -->|装配回调读快照 · 运行实例读写会话| P
  P -.->|编排、资源与运行上下文| W
  A -->|模型推理或工具请求| X
  X -.->|推理结果或工具数据| A
  T ~~~ X
  B ~~~ P
  P ~~~ X
  style BASE fill:#fffaf0,stroke:#cc942d,stroke-width:2px,color:#775117
```

**两条路径都回到 Workflow。** 例如，函数 Step 取参 → Workflow → Agent 判别 → Workflow → Condition 判断 → Workflow 按选中路径继续。两块表示不同职责，不是两个独立引擎，也不表示默认并行。Step 既能绑定函数，也能绑定 Agent 或 Team；回指箭头表示交还结果，只有配置 Loop 才按循环条件重复执行。

**任务队列是一组职责，不是新增服务。** 同一列合并展示平台提交接口、Durable Queue 和 QueueWorker。标注「接口」的箭头表示提交方，标注「Worker」的箭头表示后台执行方。

**装配发生在执行前。** 入口校验身份、冻结配置，保存运行记录后投递工作流作业。QueueWorker 领取作业，项目代码通过组件解析回调读取快照，用 Registry 解析可信引用，创建 Agent 并绑定 Step，再启动或恢复 Workflow。Java 不直接调用 Worker；普通步骤和并行分支不单独入队。

Native Steps 是原生步骤与控制的展示分组。函数 Step 和 Agent 工具按各自契约访问 Java 或外部服务，协议适配不形成独立执行层。

## Risks / Trade-offs

| 风险 | 缓解 |
| --- | --- |
| 本地无 PostgreSQL 导致无法验收 | `core/config.py` 启动时校验；集成测试用 `JUDGMENT_TEST_DSN` 显式跳过；纯逻辑单测不依赖 DB |
| 崩溃恢复窗口的语义错误（重复写/漏写） | 幂等键确定性生成；`write_receipt` 唯一键 + 请求哈希；恢复前核实回执；隔离库跨进程验证失主重领与额度耗尽 |
| Agno 3.3.5 自定义离线模型接口不稳定 | 离线模型放在 `models/offline.py` 单点适配；Agent 构造集中在 `agents/factory.py`；对外只暴露 `build_model`/`build_agent` |
| 真实 `data-search-mcp` 工具名未知（25 项未逐项核对） | 本地 stub 固定 25 项夹具；交集与报告逻辑与真实服务解耦；真实联调另行授权 |
| 动态分派/汇合竞态（重复通知、乱序） | 全部状态转移走 `flow_run` 行锁 + 条件 UPDATE + 唯一约束；`joined_at WHERE IS NULL` 保证只汇合一次 |
| dry-run 与实写行为漂移 | 共用同一校验器与字段白名单，仅替换 `WriteSink` 实现；对比测试断言写请求计数为 0、业务回读不变 |
| 演示页扩大为前端工程 | 只做单文件原生页面，数据全部来自后端接口；不引入构建链 |

## Migration Plan

1. 先在隔离库演练；备份表结构、版本摘要、在途清单并核对恢复能力。已有库用幂等增量迁移，不重复初始化。七表加备注，格式字段默认 1，新增列先可空；旧版本不改摘要。放宽 entry/edges 非空，以格式互斥约束保护旧版；格式 2 禁用 handler_key。
2. 先建两个唯一索引（切换前确保 slot 非空、position 为正，避免 NULL 绕过唯一性）：根级按版本三键、slot、position，非根再含 parent_code，分别用父键为空与非空过滤。旧行 slot 回填 steps；核查通过后事务内替换旧的版本内全局 position 唯一约束，加入父级复合外键。业务单元确认及待写引用先复用运行状态，按运行版本条件更新，禁止复制队列。
3. 先部署双格式可读版本。旧任务固定原链排空，按租户发布新版本，只让新运行走原生链。投递、恢复按运行归属互斥；新链未完成前保留相应 Worker。隔离库完成双版本、越权、故障、恢复、dry-run 和业务回读验证后，才申请联调库切换。
4. 回退只切新请求的发布版本；已受理任务保留快照及原执行归属。若故障影响原生恢复，停止新投递，隔离未决作业，按回执核对后受控恢复。不删表、不降级重放、不清空既有业务数据。

## 验收边界

本地 POC 用独立 PG、离线模型、顶层人工确认、显式重入队及模拟回执完成 13 单元恢复；非真实 Java 或网关联调。另测顶层条件审核：自动通过进入后继，人工暂停，拒绝和非法值显式终止后框架仍可能 completed。组合方案须在正式工程复测条件审核跨进程续跑、反序列化回调、并发限额、实际 AgentOS 入队与 Java 独立回读，不以 POC 代替验收。

## Open Questions

- 已批 BIZ-01 的 C51 为 2380 元/吨，现有 seed_data.py 与 V4.0 为到港量 2380 吨。待业务确认指标编码和量纲，禁止混用或默改规格；冲突未解决前不签收该样例。

- 真实 `data-search-mcp` 25 个工具名称与 23 项白名单的逐项核对，待另行授权联调时补齐；不影响本期本地 stub 验收。
- 一期 `ZhihuiIndicatorClient` 是否即业务所称“智慧产研”，待有权限访问时核对；本期指标工具用离线合成实现同一接口契约。
- 是否引入 `model_credential` 凭证目录表：本期明确**不建**，以 `model.credential_ref` 存环境变量引用；后续需要数据库托管凭证时另立变更。
