# 从 PG 节点行到 Agno Workflow：六种结构一次跑通

先看两条入口。`core/flow_graph.py:native_tree` 恢复树，`workflows/assembly.py:assemble_native` 调用 `Workflow.from_dict`；下面的例子走这条路。联调页面则走 `runtime/demo_api.py → runtime/trial_runtime.py → workflows/judgment_workflow.py:assemble`，用 `ordered → children → bind` 构造原生对象。后者处理 Step、Parallel、Condition 和放行 Router，不代表已接通 Steps 和 Loop。两个入口的 config **不是同一种 DTO**，不要直接把下面的样例写进联调库。

## 1. 查什么

`orchestration` 示例投影：`{"tenant_id":"test","flow_code":"sample","version":1,"options":{}}`。在服务端先校验租户权限和发布状态，再用同一组身份查明细。占位符为 psycopg 绑定参数，绝不拼 SQL。

```sql
SELECT tenant_id, flow_code, version, node_code, node_name, node_type,
       parent_code, slot, position, config, contract, remark
FROM public.orchestration_node
WHERE tenant_id=%s AND flow_code=%s AND version=%s
ORDER BY parent_code NULLS FIRST, slot, position;
```

一行是一个节点，不是一条连线。例如：

```json
{"tenant_id":"test","flow_code":"sample","version":1,"node_code":"first","node_name":"左支","node_type":"Step","parent_code":"both","slot":"steps","position":1,"config":{"executor_ref":"left"},"contract":{},"remark":null}
```

前三列限定租户、流程、版本。`node_code` 是稳定标识，映射 name，Step 还映射 step_id；`node_name` 和 `remark` 用于中文展示及备注。`node_type` 选组件；`parent_code` 空表示根，`slot` 选父对象参数，`position` 只在同一父节点同一槽内排序。`config` 经过白名单检查再传参；`contract` 独立按编码保存，不会自动变成模型提示词或触发校验。

## 2. 行怎么变成参数

| 类型 | 字典树中的参数 | 对应原生对象语义 |
|---|---|---|
| Step 单步 | executor_ref=left；项目补 max_retries=0 | `Step(name="first", step_id="first", executor=left, max_retries=0)` |
| Steps 顺序组 | steps=[both] | `Steps(name="group", steps=[both])` |
| Parallel 并行 | steps=[first, second] | `Parallel(first, second, name="both")`，顺序不保证完成次序 |
| Condition 条件 | evaluator=allow；steps 和 else_steps | `Condition(name="gate", evaluator=allow, steps=[group], else_steps=[fallback])` |
| Router 路由 | selector=choose；choices | `Router(name="route", selector=choose, choices=[repeat])` |
| Loop 循环 | end_condition=stop；max_iterations=2 | `Loop(name="repeat", steps=[finish], end_condition=stop, max_iterations=2)` |

后三种回调由适配层补对应的 `*_type="function"`。Step 目标只能四选一：`executor_ref → executor`、`agent_id → agent`、`team_id → team`、`workflow_id → workflow`。引用必须先获授权，再能从 Registry 解析到对应对象。项目 `assemble_agents` 当前注入 agents 和 functions，不会凭 ID 自动替你创建 Team 或子流程。联调配置 `binding.stage` 则由 `bind` 选函数，不等于 `executor_ref`。

## 3. 离线运行（仓库根，Git Bash）

下面整段 Python 可直接粘到 `PYTHONPATH=backend/app backend/.venv/Scripts/python.exe -B` 的脚本环境运行。模拟查询结果，不连接 PG、模型或 Java。打印第一行和完整树即可对照参数。

```python
import asyncio
import json
from agno.registry import Registry
from agno.workflow import StepOutput
from judgment_agent.core.flow_graph import native_tree
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.workflows.assembly import assemble_native

key = dict(tenant_id='test', flow_code='sample', version=1)
def row(code, title, kind='Step', parent=None, pos=1, slot='steps', **config):
    return dict(**key, node_code=code, node_name=title, node_type=kind,
                parent_code=parent, slot=slot, position=pos,
                config=config, contract={}, remark=None)

records = [
    row('first', '左支', parent='both', executor_ref='left'),
    row('second', '右支', parent='both', pos=2, executor_ref='right'),
    row('both', '并行', 'Parallel', 'group'),
    row('group', '顺序组', 'Steps', 'gate'),
    row('gate', '判断', 'Condition', evaluator='allow'),
    row('fallback', '备用', parent='gate', slot='else_steps', executor_ref='left'),
    row('route', '选路', 'Router', pos=2, selector='choose'),
    row('repeat', '复核', 'Loop', 'route', slot='choices', max_iterations=2, end_condition='stop'),
    row('finish', '结束', parent='repeat', executor_ref='right'),
]
calls = []
async def left(step_input):
    calls.append('left')
    return StepOutput(content='left')

async def right(step_input):
    calls.append('right')
    return StepOutput(content='right')

def allow(step_input):
    return True

def choose(step_input, step_choices):
    return step_choices[0]

def stop(outputs):
    return True

refs = {'executor_ref': {'left', 'right'}, 'evaluator': {'allow'},
        'selector': {'choose'}, 'end_condition': {'stop'}}
graph = native_tree(key, records, refs)
print(json.dumps([records[0], graph['steps']], ensure_ascii=False, indent=2))
frozen = {'key': key, 'options': {}, **graph}
registry = Registry(functions=[left, right, allow, choose, stop])
workflow = assemble_native(frozen, snapshot_digest(frozen), key, registry)
assert not calls
result = asyncio.run(workflow.arun('sample', stream=False))
assert result.status.value.upper() == 'COMPLETED'
assert sorted(calls) == ['left', 'right', 'right']
print(result.status, calls)
```

`assemble_native` 先检查身份和摘要，再调用 `Workflow.from_dict({'id': expected_digest, 'name': key['flow_code'], 'steps': frozen['steps'], 'telemetry': False, **frozen['options']}, registry=registry, strict=True, db=db)`。示例就地算摘要只为了演示，生产应与受理时保存的可信摘要比较。真实字典路径的读取见 `core/snapshot.py:load_native`，集成用例见 `backend/tests/test_native_assembly.py`。

## 4. 怎么读运行结果

`arun` 才开始调度。Agno 给 executor 传 StepInput，回调可通过 `step_input.get_step_output('first')` 读取可见前序结果；返回 `StepOutput(content=...)`。这里 allow 为真，两个并行分支各跑一次；choose 选中循环，stop 在第一轮返回真，因此右支函数总计运行两次。把 allow 改为假会改走 fallback，断言也要相应调整。这里没有模型，所以没有隐含的业务校验。

要查项目函数，先看联调页「函数目录」：原生引用见 `workflows/native_rules.py:REFS / callbacks`，联调绑定见 `workflows/judgment_workflow.py:assemble`。只注册代码中受信函数，数据库不保存 Python 表达式。
