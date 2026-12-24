# jf-agent-pipeline-demo｜执行链路实施记录

阶段：executing-plans。本文记录实施和差距，不替代已批 design、specs、tasks，不表示验收通过。涉及已批范围变化的部分先由本人 reopen 再实施。

## 目标链路与验收点

1. **受理**：Java 建档后只提交 request_id、flow_code、event_id、business_version；用户和租户来自可信认证上下文。先查同租户幂等键；指纹相同返回已有 run，不同拒绝。并发首次提交靠原子唯一约束收敛。不要把可变宽表传给队列。
2. **主动拉规则（6.1–6.2）**：新运行由 Python 普通函数查 Java，不让模型决定预算。拟在 orchestration.options 指定 rule_provider 和模块范围，节点 config.binding 指定 source、module、stage；只允许受信引用。事件库、研判任务、交叉研判分别解析规则版本、对话上限、重试、业务阈值和资源引用。按设计的版本接口 GET /internal/modules/{module}/stages/{stage}/rules/{version}?category_id=… 读取；首次如何解析当前版本待 Java 确认。对租户、品类、阶段、版本逐项核验。PG 解析模型、Prompt、分析师及工具；运行限制不得超过部署硬上限。
3. **冻结与排队（5.1、6.2）**：固化流程版本、规则和资源不可变引用及摘要，凭证只存引用。复用 Agno 持久队列 agno_jobs，任务仅带身份、版本、快照引用和执行所需小参数。提交被拒绝不显示排队成功；队满返回可重试错误，以原 request_id 查询或重投。当前 Demo 并发配置 4、入队 max_depth=20、max_attempts=1，不等于千级吞吐。
4. **领取与取数（7.3）**：QueueWorker 取得资源后复核权限，按租户、事件 ID、业务版本向 Java 读事件。现状和工具数据只按节点需求读取。版本不存在、撤权或摘要不符即阻断，不能退回最新版。业务快照由 Java 保留，Python 不另建队列或业务宽表。
5. **执行（9.1、10.2）**：原生 Workflow 调度。每节点按运行证据展示上游交接、实际输入、处理过程、实际输出、校验明细、下游交接。记录调用目标、版本、耗时、工具、输出字段、判定规则和失败位置；不采集模型思维链。声明的消费者与确实收到输入分开，模型返回不等于输出合格。
6. **写入与交接（7.3、11.1）**：Java 负责事务、权限和发布。创建任务 → 冻结分工 → 单元回填 → 汇合交接。按业务身份、轮次和单元幂等；写入后 GET 回执及表单独立核对身份与字段，差异阻断。临时表单不生成真实回执，不宣称已落库。超时先查回执再决定重发，不重复推理。
7. **恢复与验收（10.2、12.2、14.1）**：重试、人工恢复复用原版本和剩余预算；新请求才解析新规则。回归覆盖同键并发、跨租户、旧版本失效、队满、领取后崩溃、回执丢失、GET 不一致、历史缺证据。100 作业积压需隔离环境和匹配容量，千级负载单独压测，不从并发设置推断。

## 当前实现与差距

- 联调入口 `runtime/demo_api.py:trial_app`，`/api/preview`、`/api/trials`；旧接口兼容，既有部署标识保留以免历史查询和在途任务失联。运行由 `runtime/trial_runtime.py` 负责，联调对象由 `workflows/judgment_workflow.py` 装配，分析师执行见 `workflows/analyst_execution.py`。六类字典路径见 `docs/agno-native-assembly.md`。
- 当前 freeze 在入队前读取 Demo event 和 snapshot，领取时重新比较摘要；不是延迟加载。轻量 payload、流程级配置扩展和 Java 版本服务未接通，需先对齐设计与接口。不能直接给当前 options 填未支持的键。
- 页面读取本次快照、原生 step_results 及进程内调用轨迹。重启或轨迹淘汰后可能只剩输出。新联调展示已执行的部分校验，未记录的项目不判通过。目录区分原生允许引用和联调绑定，不提供任意代码执行入口。
- 事件判别目前只严格检查 relevant 布尔值。风险高低、利多利空、内容类型、置信度及审核门槛待事件库 PRD v0.5 原件逐项核对，不猜枚举，也不将全流程交接字段全部塞给首节点。未完成正式业务验收。

## 12 月 23 日增补：事件库优先

已定位《事件库 PRD v0.5》§6.2–6.4、§6.8–6.9、§6.13、§14.1 及华泰 09 目录；上文“待原件”状态已解除。保留旧全链对照，新增独立事件库调试入口，使用同一 Agno 队列。受理时查模拟业务规则、锁定模型与五份本地原文摘要，领取后按版本读事件。首轮按 08→04→05→06→07 验证接口，04 依赖 08 是原文适配，不表示正式加工顺序变更。正式拆分、图谱与传导、走势、放行、26 项交接和可回读写入未验收。红线不设默认值。按最新要求合并为 `docs/事件库判别与流程联调.md`。

### 后续设计与实施清单（待确认，非完成记录）

详见 `docs/04-事件库执行流程与接口设计.md` 目标设计。已批 design 第 169 行保留 04 独立取值，第 177 行要求原生并行。拟调整 Java 取规则协议及判别边界，先确认设计变更，不改旧运行和审批记录。

- [ ] 6.1–6.2：统一模块、阶段绑定；按流程范围一次取 Java 规则并冻结 ExecutionPolicy；校验幂等、租户、缺省、显式零、无效配置、重启恢复和版本漂移。
- [ ] 6.3、8.2：判别 Agent 统一返回、图谱独立并行，补齐相关性、走势及路由。按原 PRD 限制单次调用环节；覆盖候选非空、缺图、无关、低置信、预算耗尽、重试和审核恢复。
- [ ] 10.2：页面区分规则准备和原生节点，展示策略来源及实际计数；按版本解析旧八步和新流程，保留双编号查询。旧版离线回归 48 通过、1 项隔离库测试排除；两条历史回查分别 2/8、7/8，不作新版验收证据。
- [ ] 先模拟 Java 离线联调，再按授权用独立草稿与合成事件实跑；确认未触发正式写入。完整链再核对 26 项交接、写后回读、任务和交叉研判绑定。

### 设计 v4.1 通过后的独立并行预演

本机 `runtime/demo_api.py:preview_app` 仅监听 127.0.0.1:18795。`POST /api/event-library/preview` 固定合成样例，调用模拟 Java 批量规则接口，冻结阶段策略并校验摘要，再执行 Agno Parallel、Condition、Router。`workflows/event_parallel.py` 的模拟回包与本次预演计数不代表正式模型或持久化预算。候选、图谱及历史取自合成事件，不是独立业务查询；未替换 18794 的原收费链路。原生并行逆序、红线、无关、空图、超限和重试测试见 `backend/tests/test_event_parallel.py`。九组离线回归 69 通过，隔离库用例 1 个排除；本机预演 6/6，模拟进研判，零正式写入。真实 Prompt 合并、授权工具、持久化预占与恢复、独立 PG 版本和真实模型验收仍待实施。

### D10.1 统一联调台首批实现

18796 原入口四菜单；授权本机编辑另存草稿，不发布。`backend/tests/test_flow_console.py` 先红后绿，后端全量 193 通过、66 跳过。91 库四个版本校验通过（25、27、11、8 节点）；事件库 V2 在事务内另存、回读后回滚，最新仍为 V2；未授权保存 403，过期版本 409。V2 免费预演 6/6，DOM 交互检查覆盖四菜单、历史和六区。当前只对兼容原结构的事件库版本开放免费预演；真实运行固定 V2。未验证并发双写、完整研判执行器和正式人工审核；旧记录无逐字段交接证据。

### 2026-12-23 综合联调与真实队列

`demo.event_apps:console_app` 本机 18796，模拟 Java 与真实千问隔离。`demo/event-library/2` 11 节点、七份独立资源。18 个公开方法，六个只读样例 HTTP 200。首次 `event-32c1444caa9948eba84c0f3b04d3ca09` 判别三次结构失败，图谱成功，业务未放行。明确十字段 JSON Schema 后独立运行 `event-2173d9073565421586b84b221e34fbd8` 六步通过，五次模型调用无重试，六次业务 HTTP 均 200。合成事件中风险，模拟进研判，未创建任务或发布。重复提交与双编号回读一致，独立进程禁用模型后重建 Workflow，已校验步骤全部复用，预算不变。未做进程中途崩溃与租约接管验证。

`backend/.venv/Scripts/python.exe -B -m pytest backend/tests -q --tb=line` 191 通过、66 跳过；协议调整后 `backend/tests/test_event_console.py backend/tests/test_event_parallel.py` 12 通过。`openspec validate jf-agent-pipeline-demo --strict` 通过。非正式 verify。

### D12 隔离联调：真实模型与编排路径（未验收）

- `demo.business_service.local_rehearsal.local_session` 仅使用临时回环端口、内存预算和只读开发库，显式加载 `local-event-2`。与正式 Worker 共享原生树构造、模型计量、校验；不入队、不发布、无业务写入。图谱 Prompt 和模型是本地显式配置，非已发布绑定。
- V3 / EVT-CORN-001 / v1：90ef0a12-7d3d-4fe6-86fc-cf404c470127，11.98s。真实千问判别 2、图谱 2、走势 1 次，均 HTTP 200，合计 18652 tokens。模型发起 history、market、graph 三次覆盖查询；无其他同品种同类事件，快照缺行情和图谱。仅验证证据缺失情形，严格限制风险为 null、路径为空；相关性 true，走势为空，路由 needs_human，未产生审核工单。
- 两份数据库树使用独立叶子替身各跑 6 组控制路径；验证互斥、终止、可选修订与交接，非真实审批/业务执行。V5 实际规则缺失，修复误取样例规则后拒绝受理。真实业务回执、正式 Java、其他放行分支未验收。
- 新增测试首次 3 失败，修复后 37 项定向回归通过；启用本机 PGlite 后 `backend/.venv/Scripts/python.exe -B -m pytest backend/tests -q --disable-warnings --tb=line` 246 通过、66 跳过。

### D12 阶段记录：身份迁移与编排草稿（未验收）

- 开发库经授权、备份与核对后事务迁移 agent_type。原 8 位分析师及版本逐行不变。身份备份 `.git/agent-identity-before-20261223-204904.json` SHA256 `98186212f231e8a3650d10639a4b59724b65bf580bdf2abee93cdecdba72e1c0`。原节点备份 `.git/orchestration-before-identity-20261223.json` SHA256 `8dd698b6e0ce874168275a5bbf4066ac85949dd0373629a07893632b7c6a7920`。
- 独立 Java JDBC 迁移工具先事务演练回滚再提交；非正式 Java 业务服务。新增四个停用通用身份及版本 1 草稿，判别 5 个 Prompt 引用、走势 1 个，图谱和拆题暂未绑定。事件库 V3、完整研判 V5 分别 11、25 节点，逐节点回读与清单一致，保留 V2/V4。新版本仅供检查，目录未经正式 Java 确认，禁止直接发布。
- 先红后绿：新增身份、路由终止、动态候选分派、写入回执测试。启用本地 PGlite 后 `backend/.venv/Scripts/python.exe -B -m pytest backend/tests -q --disable-warnings --tb=line` 241 通过、66 跳过。`node --check backend/app/judgment_agent/web/console.js` 与 OpenSpec 严格校验通过。
- 尚缺正式 Java 规则/分工/写入服务、阶段授权筛选、已发布资源、图谱逻辑及人工审核适配，未完成全部旧路径清理。未收费、未发布、未进行端到端业务写入；离线回执和模型替身不计真实验收。

## D11 阶段记录：受理前校验与冻结（未验收）

- 新增 workflow_admission，受理前读取指定已发布编排，按授权阶段一次批取规则，冻结资源引用、策略来源、模型与凭证修订号。Worker 复查授权与工具清单。受理及执行共用树校验，禁止未来依赖、并行兄弟依赖与分支不完整的必填输入。
- 先红：受理模块缺失、模型资源编号与供应商名称不一致。首次全量发现 event_trials 反向导入 demo，改为预演入口注入。复测 `backend/.venv/Scripts/python.exe -B -m pytest backend/tests -q --disable-warnings --tb=line`：234 通过、66 跳过。OpenSpec 严格校验通过。
- 仅离线测试，未接入正式受信服务、未验证真实数据库受理与收费模型。动态分析师明确拒绝；未修改数据库结构或编排数据。

## D11 阶段记录：节点契约及原生 Worker 适配（未验收）

- 开发库 demo 租户新增 4 个停用生猪分析师及各自空资源 DRAFT v1，保留原玉米 4 人。回读共 8 人，均无发布版本。agent 的品类、分析师类型非空且类型枚举仅允许四类，流程 Agent 需要重新确认表约束设计，未改结构。
- 移除 event_contract 固定端口表和 event_live 固定收费执行器；合成预演使用 demo/preview_contracts.json，仍有模拟的业务步骤，不可当作真实运行。队列改用 bound_step，依赖受信服务提供冻结、授权、模型、工具、结构校验和业务裁决，当前本机不注入正式服务，拒绝新收费执行。
- 测试先红：改名契约被旧表拒绝、原生组件及 Worker 装配缺失。修正 Agno Step 的 skip_on_failure 参数后，离线传输替身验证零工具、一次工具两轮模型、第二轮超额阻断、HTTP 关联及已确认节点复用。`backend/.venv/Scripts/python.exe -B -m pytest backend/tests -q --disable-warnings --tb=short` 220 通过、66 跳过。未验证真实 Java、收费模型、原生持久队列端到端、正式写入和多分析师完整运行。

### D11 阶段记录：资源恢复、只读挂载和控制节点回放（未验收）

- `agents/resource_bindings.py`：按授权分别解析 Agent 和能力；以外部可信摘要核对冻结内容，再按原版本重查权限和内容。`restore_and_mount` 使用独立目录许可校验包。数据库测试使用替身，未接正式 Worker。
- `skills/resolver.py`、通用工厂和工作流快照：摘要覆盖 SKILL.md 和 references 下单层文本资料，原生 Skills 只暴露说明和资料读取；脚本、未知目录和未适配依赖拒绝挂载。旧单文件摘要不可直接作为新包摘要恢复。离线演示在装配时显式生成摘要。
- `web/console.js`：Condition / Router 显示执行结果、输入、已有检查及分支记录，不再由浏览器计算置信度阈值；交接回执单独展示。`node --check` 通过；jsdom 隔离验证改名节点的真假条件和路由六区切换。
- 先红：恢复、包摘要及恢复挂载接口缺失。全量初次 213 通过、2 失败、66 跳过；本地演示缺包摘要，修正后 `backend/.venv/Scripts/python.exe -B -m pytest backend/tests -q --disable-warnings --tb=short` 为 215 通过、66 跳过。没有验证正式 Java、真实模型自主调用或正式写入。旧事件执行器仍待迁移。

### 独立草稿增补

91 开发库 `demo/event-library/1` 独立草稿已新增 8 个节点、7 份提示词版本。运行时以 PG 草稿取代本地文件，锁定有序节点与提示词摘要；新增图谱、走势两个 PRD 适配节点，模拟路径仅用于合成事件。原 25 节点未改。04 原文示例的“事件类型”在值与 08 一致时兼容为“内容类型”，原始模型输出保留。首轮失败和复用续跑分别保留作业，不修改原运行记录。仅合成样例允许复用，校验身份、事件、规则、模型、配置及原始步骤状态。未完成真实图谱、正式 Java、审核发布和全链验收。

实跑证据：`event-26b05a1a39fa4c839120a02739932d8b` 前七步通过，走势缺最可能结果；`cd672082-4391-4590-b052-9b1232ab795f` 原输入单步修正提示后结构通过。模型把相关性置信度误作方向证据，仍须语义复核。离线七组 47 通过，排除隔离库用例 1 个；最终事件库专项 11 通过。

### D13 · V5 编排原地更新及页面联调

- 设计、任务、计划和留痕提交 c532da6。91 开发库 demo/corn-judgment/5 仍为 DRAFT，旧摘要 bd07cc9bd2ab366e16faa3466fa90b15acce440ac6eb837508cf84935b08af3e，25 节点；新摘要 3f9879b598d5cb21bf185499bd075c37b6673fe2959881d385b51d0ecf5a4e4a，41 节点。备份 %LOCALAPPDATA%/JudgmentBackups/corn-v5-bd07cc9b-before-d13.json。一次性 Java JDBC 事务先还原旧行并回滚，再锁内提交并复查相同目标无需重写。新行逐项与 backend/scripts/corn_judgment_draft.json 一致。未发布。
- 18796 浏览器展开两份 Java 契约及受理准备，核对走势初判四个输入、取底数至冻结及拆题交接。GET /api/local-business/corn-judgment/5/check 返回 200，完整 41 节点、事件模块 18 节点、16 个规则阶段，建档事件和规则查询各 200，0 模型请求、0 业务写入。保留历史 debug-59665fd8892a4ff88e0de561a15ddcbe 的原 10 节点快照，旧空 outlook 不计有效结论。
- PYTHONPATH=backend/app;. 环境下执行 backend/.venv/Scripts/python.exe -B -m pytest backend/tests/test_local_rehearsal.py backend/tests/test_bound_step.py backend/tests/test_skills_resolver.py backend/tests/test_module_rules.py backend/tests/test_workflow_admission.py backend/tests/test_flow_console.py backend/tests/test_full_draft.py -q --tb=short --disable-warnings，61 passed。先红包含缺配置、缺完整回放投影及快评分支无法提供 report_receipt，修正后通过。node --check backend/app/judgment_agent/web/console.js 通过，node --test backend/tests/node_config_view.cjs 先 2 失败后 4 通过。
- 原生容器四路离线测试使用符号执行器验证数据可达性，未验证人工审核持久恢复。正式 Java 受理和查询仅展示契约。真实历史、行情和图谱取数、语义裁决、跨租户鉴权、全程真实运行及业务写入验收仍待对接。本轮没有收费调用。
