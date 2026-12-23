# jf-agent-pipeline-demo｜V1.4 实施计划 · 2026-12-22

## D12 通用 Agent 身份与流程资源迁移（按 D12.1～D12.5 执行，冲突处优先于旧计划）

每步先写失败用例，再做最小实现并复测。以下是待执行计划，非数据库变更记录。开发租户的资源名、品类和节点数量仅用于迁移核对；不进入基座分派逻辑。Java 配置和事务端由对接方实现，不假定本仓库已有正式接口。

### 1. 身份结构与版本资源（D12.1）

- 先检索 `backend/scripts/public_config.sql`、`backend/app/judgment_agent/` 对 agent 的写入、候选查询及外键依赖。新增 `backend/tests/test_agent_identity.py`，用隔离库复现通用身份无法插入；补测非法类型、NULL 绕过、同品类重复分析师、不同租户及旧调用端。
- 分开维护新库 DDL 与存量迁移，存量脚本拟为 `backend/scripts/migrate_agent_identity.sql`。先核查冲突和备份，再事务内回填 ANALYST、调整非空和组合约束，核验原引用；显式筛选分析师。共享库执行须另授权，结构异常立即回滚。
- Java 配置端按租户及 ID 幂等核验 8 位分析师，缺失才新增 event_judge、graph_path、initial_judge、split_topics 和首个停用身份对应的草稿版本。逐项回读 12 位身份、版本、模型引用与能力清单，不从其他品类复制人设。未决图谱只占位，不作为可运行资源。
- 验证：`python -B -m pytest backend/tests/test_agent_identity.py backend/tests/test_resource_bindings.py -q -rs`。隔离库跳过不算迁移通过；核对二次执行无新增、失败回滚后原引用不变。

### 2. 两棵编排树（D12.2）

- `workflows/event_contract.py`、`runtime/workflow_admission.py`、`runtime/flow_console.py`（下文模块均相对 `backend/app/judgment_agent/`）：先用脱敏夹具复现旧短码、空契约、入口名错误、未来依赖、并行互读与互斥分支缺值。明确容器、受信函数、人工审核和动态分析师的支持范围；不支持即阻断。
- 对照 Java 确认的模块和阶段目录，从事件库 V2、完整研判 V4 分别生成 11、25 项差异清单，逐项记录父节点、槽位、位置、binding、输入来源与输出结果名。基线漂移则停；由 Java 事务创建新草稿并回读比对，不覆盖、删除或自动发布旧版本。页面只读。
- 验证：`python -B -m pytest backend/tests/test_workflow_admission.py backend/tests/test_flow_console.py -q`。合成预演配置不得作为迁移来源。

### 3. 规则和资源装配（D12.3）

- `tools/module_rules.py`、`agents/resource_bindings.py`、`runtime/workflow_admission.py`、`tools/business_http.py`：先确认 Java 批取、阶段筛选、模型和工具授权协议；覆盖越权及缺失拒绝，再接入部署服务。按请求一次批取，恢复复核原快照，不自动换新版本。阶段只能收窄版本授权，区分模型资源 ID、供应商名称、模型与凭证修订号。
- 核对 Prompt、Skill、Plugin、严格 Schema、必需工具证据和业务裁决；把实际出站次数、工具次数、步数、重试和超时分开验证。`python -B -m pytest backend/tests/test_module_rules.py backend/tests/test_resource_bindings.py backend/tests/test_skills_resolver.py backend/tests/test_workflow_admission.py -q`。

### 4. 原生执行与恢复（D12.4）

- `runtime/bound_step.py`、`runtime/event_queue.py`、`runtime/event_live.py`、`workflows/analyst_execution.py`：先验证节点改名与不同人数，再按配置组装 Agno 原生并行、条件和路由。判别单 Agent 自主调用授权工具；按 Java 候选并行报到，按裁决后的人员和题目组装独立单元，汇聚前检查缺失与重复。缺正式裁决不得自行分工。
- 逐入口清查 `workflows/event_parallel.py`、`workflows/event_library.py`、`runtime/executor.py` 等旧分派；删除固定业务路径，旧历史只读。覆盖零工具、乱序多轮、重复请求、部分失败、已确认输出复用及未知状态停发。`python -B -m pytest backend/tests/test_bound_step.py backend/tests/test_event_parallel.py backend/tests/test_core_import_without_demo.py -q`；新增动态分工与重启测试纳入全量回归。

### 5. 事务回读与切换（D12.5）

- `tools/business_http.py`、`runtime/event_queue.py`、`web/console.js`：以租户、对象和版本、阶段、执行单元核对 Java 幂等键。先测同键异参、超时查回执、事务回滚与回读不符，再经单独授权做真实联调。展示实际请求、工具来源、校验、交接、回执与回读；模型成功不等于业务落库。
- 切换前排空或隔离原 Worker；失败时停新受理、保留旧版本及未决记录，不重放未知请求，不强收紧已有引用的表约束。`python -B -m pytest backend/tests -q -rs` 和 `openspec validate jf-agent-pipeline-demo --strict`；留存命令、结果、跳过原因、版本差异和真实回执。缺 Java 协议、图谱逻辑、审核适配或相应授权时，明确列为未验收。

## D11 原生 Agent 执行与资源绑定（优先于旧计划）

1. 每项先失败后通过。核查 runtime、workflows、tools、agents、web 及 demo 的入口和固定业务行为。旧数据只读，不动在途作业，不新增运行表。
2. 先用 backend/tests/test_resource_bindings.py 验证资源来源互斥、精确版本、跨租户及未发布拒绝，再接入 agents 和 workflows 装配。冻结版本、权限、摘要，验证 Skill 只读范围及撤权。不得按短码拼接 ID。
3. 以事件判别贯通，再扩展到旧串行和完整研判。用受控模型替身验证原生工具循环、每轮预占、并发、重启、无工具和工具乱序；Java 规则不可用时阻断正式执行。清除业务专用旁路后复测改名及等价配置。
4. 只读配置和六区回放消费实际证据，验证脱敏、旧记录兼容及零重复出站。运行 backend/tests 全量回归；正式 Java、Skill 和付费验证独立列缺项。切换异常时停止新受理，保留旧快照，不自动重发或回退业务逻辑。

## D10.1 树编辑增量

1. backend/tests/test_flow_console.py 先验证非法结构、无权写入、版本冲突及回滚。
2. backend/app/judgment_agent/runtime/flow_console.py 实现租户限定查询、校验及新版本事务，接入 runtime/demo_api.py。
3. backend/app/judgment_agent/web/pilot.html 复用树及详情；四菜单和业务表单默认不展示原始报文。验证 JS 及本机路由。
4. 校验版本选择、历史冻结与监控汇总；只用免费预演，不提交收费模型请求。

## 2026-12-23 设计 v4.1 增量执行顺序

先写失败用例，再实现，逐批回归。以 `backend/.venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider backend/tests/test_module_rules.py backend/tests/test_event_library.py` 为首批命令（仓库根，PYTHONPATH 包含 backend/app 与根目录），不连接开发库。

1. `core/execution_policy.py`、`tools/module_rules.py`：策略优先级、严格字段、批次范围与覆盖、身份验证。先离线测试，后接 `demo/business_service/public_api.py` 与 `runtime/event_trials.py`。新版本冻结，旧版只按原摘要回放。
2. `workflows/event_library.py`：聚合判别输出与独立图谱并行；验证逆序完成、零历史、缺图、低置信、六格矩阵和走势失败重试。工具与模型调用前预算预占，恢复不得新增额度。
3. `web/pilot.html`、`runtime/native_view.py`：两种编号回放、原生结果与准备证据分层、拒绝泄漏。复跑七组基线后，隔离库验证并发、恢复及回滚，再按授权独立版本实跑；未取证项目保持未完成。

依据 Tasks `b4e0dab8a996644e1a0835c83fdf80ca6222bad6`、Design `6c3ff6c4943bd52e50d396a70d08b9d6f3aff73f`。本版替代 12 月 20、21 日计划的执行顺序，不删除历史证据。任务编号对应 tasks.md 的主责岗位和 63 个场景；此文不是执行记录。

## 开工条件与操作约定

1. 本版本人验证、自评记录提交后，从仓库根执行 `backend/.venv/Scripts/python.exe -B backend/opsx/commit_gate.py auto`，仅在 feat/jf-agent-pipeline-demo、executing-plans 且工作区干净时开工。保持 Python 3.13、Agno 3.3.5；不改框架源码。记录起始 HEAD 和测试基线。
2. 下列命令在 backend 目录用 Git Bash 执行，代码路径相对 app/judgment_agent，`../demo` 为独立模拟业务进程。默认不访问真实外部服务。数据库只允许 tests/conftest.py 验证的 JUDGMENT_TEST_DSN：127.0.0.1 显式端口、judgment_test 同名专库和账号、实际连接及 judgment.test_scope=isolated 一致。不得输出 DSN 或密钥。隔离条件不足则停止数据库用例，记录阻塞，不将跳过算绿。
3. 每批按行实施：先在批末列出的测试文件新增或扩展断言，用同一命令取得预期失败；若存量已通过，记录回归结果，不人为破坏。导入错误、权限缺失不算有效红灯。再做最小改动、重跑本批及前置相关套件。批次合入前执行 Ruff 和 Git 差异检查；不得删测试掩盖失败。每批独立本地提交，登记任务号、测试名、失败原因、修复提交与结果，按实际证据勾选。失败停在本批，保留现场；代码回退以独立逆向提交为准，不覆盖他人改动，不自动推送。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_db_isolation.py tests/test_core_import_without_demo.py tests/test_implicit_contracts.py
.venv/Scripts/python.exe -B -m ruff check app tests
git diff --check
```

## A｜先保护数据库边界，再换配置结构

- 1.1：先在 tests/conftest.py 和 test_db_isolation.py 加护栏，验证错库、缺标记或存在无关对象时不会误清理。改 core/tables.py、core/db.py，按 Design D2 显式初始化八张配置表，Agno 仅四张原生表，Demo 独立初始化 judgment_wide。禁止无差别建表或清空 public。空库、重复启动和恢复后按项目对象核对 12/13 表。
- 1.2：改 core/seed.py、core/seed_data.py、core/snapshot.py，导入不含密钥，验证同值跳过、异值拒绝、备注不改摘要、发布并发及旧快照不变。先盘点旧表的直接导入者；同一变更内先迁移必需导入、切断旧入口再撤定义，不留假表或双读开关。涉及 E 批原生入口的最小解耦前移，不能保持可导入时不单独合入 A。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_db_isolation.py tests/test_core_db.py tests/test_seed.py tests/test_snapshot.py tests/test_core_import_without_demo.py
```

## B｜模型、资源与分析师配置

- 2.1：新增 models/credentials.py，封装受控读取、KMS 解密边界及凭证修订校验。先用隔离测试替身模拟旧连接测试延迟返回、并发别名冲突、个人越权和密钥轮换；改地址、格式、密钥均重置关联测试，仅改描述不重置。真实 KMS 身份未落实不得标记生产接通。
- 2.2：改 models/registry.py 的 build_model 和 models/maas.py，实际请求捕获核验白名单参数、角色映射、超时和 SDK 零隐式重试。模型使用稳定记录号；拒绝未准入目标和不安全的历史恢复，确认非法输入零外呼、真实失败不切离线。
- 3.1：新增 validators/resources.py，修改 skills/resolver.py、tools/registry.py，按资源类型解析；测试路径逃逸、摘要不符、事件库只读保护和同资源不同用途。
- 3.2：改 tools/mcp_client.py、tools/authz.py，实际可见范围取发现、白名单、角色、租户、用户交集。测试 25/23 夹具差集、恢复后撤权以及认证、网络、业务错误分类。
- 4.1：在上述两条配置路径完成后改 agents/factory.py、workflows/assembly.py；验证同租户品类类型唯一、停用 v1、缺资源不可启用及快评禁网。本人版本按用途加载，不为普通阶段补产品分析师。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_models_registry.py tests/test_resource_access.py tests/test_skills_resolver.py tests/test_tools_registry.py tests/test_mcp_client.py tests/test_tools_authz.py tests/test_agents_factory.py
```

## C｜原生树、模块规则与运行快照

- 5.1：改 core/flow_graph.py 校验 12 字段及六结构，移除旧图解析；拒绝跨版本父级、非法槽位、同级重复位置、环及未受信函数。验证中文展示名和备注不充当运行标识。
- 5.2：改 workflows/assembly.py，按父级和槽位构造独享 Registry；严格试装、显式绑定会话库，验证同查询分别作为函数与 Tool。禁用配置源码，关键失败不静默继续。
- 6.1：新增 tools/module_rules.py，按 D3.1 校验 Java 返回的租户、品类、阶段及规则版本；先用契约夹具覆盖普通步骤零产品角色、固定类型歧义和缺字段拒绝，再以 Java 实际响应签收。
- 6.2：调整 freeze_agents 和 core/snapshot.py，分开冻结前三环节与完整链。核对模型修订、Prompt、Skill、候选及摘要，故意改资源后验证阻断；冻结不创建分析实例。
- 6.3：改 validators/contracts.py 与 workflows/native_rules.py，测试 03 空数组、多事件、失败以及 08 数量、来源、枚举、置信度，04 分类独立读取。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_flow_graph.py tests/test_native_release.py tests/test_native_assembly.py tests/test_snapshot.py tests/test_validators.py
```

## D｜业务读写和试运行

- 7.1：改 tools/business_http.py、../demo/business_service/app.py 和 store.py。以独立进程身份测试枚举操作、事件及底数读取、放行后并发建同一任务。C51 编码、来源、时间及单位由业务方确认，禁止将吨和元/吨混用。
- 7.2：业务开发提供实际 contract；改 validators/contracts.py、validators/mapping.py，必填项、类型、来源和目标列整批校验；区分客户端零请求和业务端零变更。
- 7.3：独立业务服务锁后按轮次、人、题局部合并值与回执。并发交错提交、丢失响应和同键异值分别验证三份结果不互盖、原键复用和 409。写后独立 GET，不以回显代替。
- 7.4：改 runtime/dryrun.py 和装配入口，移除实写客户端，以原生会话合并拟写增量。无任务事件走完全程，实写计数零，跨运行不可见，前后业务回读相同。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_business_service_read.py tests/test_business_service_write.py tests/test_business_http.py tests/test_validators.py tests/test_dryrun.py
```

## E｜原生作业、放行与审核

- 8.1：改 main.py、api/routes.py、runtime/native_jobs.py。先测并发同键、Session 提交后中断、入队后丢响应、Job 清理后复查和摘要篡改，再接 QueueWorker。只补确认从未投递的原 ID。核查 runtime 下 engine、executor、queue、worker、waits、dispatch、recovery 和 observability/events.py 的引用；先将仍有效的企业断言迁到原生测试，再移除只服务旧链的代码与表引用，保留 inventory、demo.py 行为。禁止按文件名整批删除。
- 8.2：改 workflows/native_rules.py、runtime/native_jobs.py 的 review_job 和 full_workflow。判别与图谱并行，验证无关提前结束、95 自动、40 人审、拒绝和未知分支。暂停后重启，复查当前权限与原要求再 continue_job；存储失败零副作用，重复同值不重放，冲突拒绝。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_native_queue.py tests/test_native_review_trace.py tests/test_runtime_integrity.py tests/test_api_routes.py tests/test_demo.py
```

## F｜两轮并行、恢复和交接

- 9.1：替换 workflows/native_rules.py 中 collect_reports 仅读取状态的逻辑，接 workflows/native_dispatch.py。EVT-CORN-001 每轮一次共享清单，四人各一次首次调用，每次最多 30 秒；核对事件 26 项、本人模型人设和规则 Prompt。测试缺少、无理由、越界、仅挂 MCP，按人写入后回读并冻结计划。
- 9.2：扩展 bind_dispatch、dispatch_plan，政策 Q1、市场 Q1/Q2、数据 Q2/Q3、技术不参与，得到四组报到和五个独立单元。只给确认待执行者建 Agent；五个动作记录实际调用、时间及引用，不写成五节点。验证建任务截止时点、无数据、服务不可用和引用错配。先保留内部原生 Workflow 包装；直调 Parallel 未证明父 Run 持久化等价前不替换。
- 10.1：接 Java 既有再试入口与 api/routes.py，验证任务版本、阶段、再试轮次去重。无人参与从报到再试，拆题复用底数，停用提示词不立即重试，定稿只重交接。原 Job 技术恢复不刷新版本。
- 10.2：在模型、工具和分派边界注入超时、超步与响应丢失；核对默认 30 步、120 秒、额外两次重试，单元从首步重做。先查原键，确认未提交优先重送原值，未知或冲突阻断。
- 10.3：先编写隔离多进程故障用例，待 11.2 接通后完成联合复验。审核恢复后在第 12 份提交、第 13 份未启动时强退，验证租约回收、旧代次失效、授权重入队。无工具样例只补第 13 份，模型入口/独立结果/汇合为 13/13/1。另投 100 个独立作业，分别采集作业和跨运行分析峰值，均不超过 4，全部终态可查。
- 11.1：改 workflows/rules.py 和 native_rules.py，测试无贡献至少 20 字不计缺席、失败按人去重、整单阻断策略；全员失败暂不交接，未知不能算失败继续。
- 11.2：按计划去重一次汇合，独立核实八组表单，评价可空不可缺。核对实际模型调用，全部成立不改卡，有异议仅第三轮改卡后校验格式和引用。最终只交接 READY_FOR_REPORT、published=false。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_native_dispatch.py tests/test_workflows_rules.py tests/test_native_analysis_chain.py
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_native_full_local.py tests/test_native_queue.py tests/test_native_review_trace.py
```

## G｜联调页与隔离迁移演练

- 12.1：改 api/routes.py、runtime/native_view.py、observability/redact.py，验证同事件中英文对照、跨租户 404、只读操作 403、业务再试和运维恢复分权。落库前过滤秘密及敏感报文，响应再做白名单。
- 12.2：改 web/pilot.html。浏览器实测刷新审核点、按人题和尝试展开、实际工具与挂载区分、12/13 缺项阻断。保留脱敏截图和运行号；静态页面测试不代替浏览器验收。
- 13.1：拟新增 backend/scripts/migrate_judgment_public.py，默认只读生成对象、版本、摘要与映射清单；实施前先写 test_native_migration.py 的冲突及无损断言。只用获准备份在隔离目标恢复，逐版核对旧三 Schema、V3 草稿及 27 节点、历史 ID、原摘要、业务字段及回执。不生成虚假历史作业。
- 13.2：隔离演练重复初始化、同名冲突、停写后指纹变化、提交前回滚、放流前整套恢复与放流后增量对账。保留逐键差异清单；备份不可恢复、映射不唯一或任何数据未覆盖均中止。

```bash
.venv/Scripts/python.exe -B -m pytest -q -ra tests/test_api_routes.py tests/test_observability.py tests/test_web_ui.py tests/test_native_migration.py tests/test_db_isolation.py
```

## H｜真实联验、全量回归与独立切换

- 14.1：获得调用、数据和费用授权后，从联调页先跑 qwen3.6-plus 前三环节，再跑完整链。记录运行号、实际 Function Calling、读写回执、独立 GET、模型耗时及可用 token 指标。真实 Java、MCP 发现与 23 项授权、智汇、联网、浏览器分别登记，缺权限或连接失败如实阻塞，不切离线。隔离夹具不可当真实证据。
- 14.2：在 backend 执行下列全量命令；在 openspec/changes/jf-agent-pipeline-demo/verify.md 按 63 个 Scenario 登记任务号、环境、测试名、结果、证据路径、跳过原因和未决项。联验失败不进切换。实施阶段完成后依次走本人验证、自评与 Verify，不自动归档。

```bash
.venv/Scripts/python.exe -B -m ruff check app tests
.venv/Scripts/python.exe -B -m pytest -q -ra
```

仓库根执行 `openspec validate jf-agent-pipeline-demo --strict`、`git diff --check` 和 `git status -sb`。

- 13.3：最后才申请 91 切换，计划审批不等于切换授权。需 14 通过、窗口及恢复责任人落实、停写排空、最终备份隔离恢复成功。锁内复查指纹，事务迁移，保持入口关闭直至原生查询、权限和业务回读通过。失败先停写，未放流切回已验证旧应用与数据；已放流先保全增量并对账，无法无损合并则前向修复。旧对象清理另批；未获授权保持未执行，不勾选。


## D13 实施顺序（取代旧草稿迁移顺序）

1. 为 V5 配置、模块投影、完整快照和空走势增加失败用例。按配置修复后运行 pytest 和 Node 脚本测试；不得按业务编码切换执行器。
2. 对 91 库唯一 V5 开发草稿读取摘要，生成隔离备份。Java 独占目标写入窗口，核验在途状态、前后摘要及逐行内容，先演练回滚再提交数据库事务。已匹配则只回读，历史按原摘要回放。
3. 受理和查询按 D13 两契约展示。核对租户授权、同号同输入、同号异输入、并行活动节点与范围外状态。区分接口约定和正式接入。
4. 打开 18796 验证整树、准备阶段和节点交接，运行本地只读规则检查。演练暂停、恢复、快评交接与空值异常。禁止把离线结果当作正式验收，收费和发布另行授权。
