"""Native Agno tool loop. Budget each non-streaming provider request at transport dispatch."""
import asyncio
import json

import httpx
from agno.agent import Agent
from agno.models.openai import OpenAIChat
from openai import AsyncOpenAI

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.native_view import safe
from judgment_agent.tools.business_http import http_trace
from judgment_agent.runtime.output_contract import OutputContract, OutputMismatch, parse_output


def check_output(raw, spec, schemas, evidence, decide, record):
    """Strict schema, actual successful tool evidence, then trusted business decision."""
    schema = schemas.get(spec.get('output_schema'))
    if not isinstance(schema, OutputContract) and (schema is None or schema.model_config.get('extra') != 'forbid'):
        raise ValueError('缺少严格输出协议')
    value = parse_output(raw, schema)
    record('validation', '结构校验通过', 协议=spec['output_schema'])
    required = spec.get('required_tools', [])
    if not isinstance(required, list) or not all(isinstance(x, str) and x.strip() for x in required):
        raise ValueError('工具证据要求无效')
    actual = {item['name'] for item in evidence if item.get('call_id')}
    if set(required) - actual:
        raise ValueError('缺少已成功调用的工具证据')
    record('validation', '工具证据校验通过', 必需工具=required, 实际工具=sorted(actual))
    if decide(value, evidence) is not True:
        raise ValueError('业务裁决未确认')
    record('validation', '业务裁决通过')
    return value


async def run_agent(*, ledger, code, policy, model_id, base_url, api_key, instructions,
                    data, tools, skills, mounts, validate, transport=None, provider_model=None, response_schema=None):
    pending, seen, successful = {}, set(), []
    blocked = False
    sequence = 0
    deadline = None

    def record(kind, title, **details):
        with ledger.edit() as state:
            step = state['steps'].setdefault(code, dict(节点=code, status='running'))
            step.setdefault('动作', []).append(safe(dict(kind=kind, 动作=title, **details)))

    def reserve(key, payload, tool=False):
        nonlocal blocked
        try:
            if blocked or ledger.reserve(code, key, snapshot_digest(payload), policy, tool):
                raise ValueError('不可重发已确认调用')
        except Exception:
            blocked = True
            record('failure','预算不足或请求不可重发',预算拒绝=True)
            raise

    class Meter(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            nonlocal sequence, blocked
            body = json.loads(request.content)
            if blocked or body.get('model') != model_id or body.get('stream') or request.method != 'POST':
                raise RuntimeError('模型请求不符合冻结配置')
            sequence += 1
            key = f'model:{sequence}'
            for attempt in range(1, policy.max_retries + 2):
                reserve(key, body)
                meta = dict(序号=sequence, 尝试=attempt)
                record('model', '请求模型' if attempt == 1 else '重试模型', **meta, 模型=model_id,
                       路径=f'{request.method} {request.url.host}{request.url.path}',
                       输入=[dict(role=x['role'],摘要=snapshot_digest(x)) if x.get('role') in ('system','developer','tool')
                           else {k: x[k] for k in ('role','content','tool_calls','tool_call_id') if k in x}
                           for x in body['messages']], 可用工具=body.get('tools', []))
                response = None
                retryable = True
                failure = '模型返回格式错误'
                try:
                    # Leave room for retries inside the immutable overall step deadline.
                    remaining = deadline - asyncio.get_running_loop().time()
                    retries_left = policy.max_retries + 1 - attempt
                    backoff = sum(min(2 ** i, 4) for i in range(attempt-1, policy.max_retries))
                    async with asyncio.timeout(max(0.01, (remaining - backoff - 1) / (retries_left + 1))):
                        response = await upstream.handle_async_request(request)
                        await response.aread()
                    meta['状态码'] = response.status_code
                    if not response.is_success:
                        retryable = response.status_code in (408, 429, 500, 502, 503, 504)
                        failure = f'模型 HTTP {response.status_code}'
                    else:
                        payload = response.json()
                        msg = payload['choices'][0]['message']
                        requests = msg.get('tool_calls') or []
                        evidence = safe(dict(输出=msg.get('content'), 工具请求=requests))
                        meta.update(请求号=payload.get('id'), tokens=(payload.get('usage') or {}).get('total_tokens'), **evidence)
                        batch = {}
                        for item in requests:
                            ident, fn = item['id'], item['function']
                            if not ident or ident in seen or ident in batch:
                                blocked = True
                                raise RuntimeError('工具请求标识重复')
                            batch[ident] = (fn['name'], json.loads(fn['arguments']))
                        if not requests and response_schema is not None:
                            parse_output(msg.get('content'), response_schema)
                            if msg['content'].strip().startswith('```'):
                                meta['格式处理'] = '已识别完整 Markdown 代码块，内部 JSON 校验通过'
                except (httpx.TransportError, TimeoutError) as exc:
                    failure = type(exc).__name__
                except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                    failure += ' · ' + type(exc).__name__
                    if isinstance(exc, OutputMismatch):
                        meta['字段错误'] = exc.errors
                else:
                    if response.is_success:
                        seen.update(batch)
                        pending.update(batch)
                        ledger.finish(code, key, 'ok', evidence)
                        record('model', '模型返回', **meta)
                        return response
                if response is not None:
                    await response.aclose()
                ledger.finish(code, key, 'invalid', failure)
                exhausted = attempt > policy.max_retries
                record('model', '模型响应失败', **meta, 原因=failure, 可重试=retryable, 重试耗尽=retryable and exhausted)
                if not retryable or exhausted:
                    raise RuntimeError(failure)
                await asyncio.sleep(min(2 ** (attempt-1), 4))

    async def hook(function_name, function_call, arguments):
        nonlocal blocked
        matches = [key for key, pair in pending.items() if pair == (function_name, arguments)]
        if len(matches) != 1:
            blocked = True
            raise ValueError('无法唯一关联模型请求')
        ident = matches[0]
        pending.pop(ident)
        reserve(ident, [function_name, arguments], True)
        trace = []
        token = http_trace.set(trace)
        try:
            record('tool', '请求工具', 发起方='模型', 工具=function_name, call_id=ident, 入参=arguments)
            result = await function_call(**arguments)
            proof = dict(name=function_name, call_id=ident, digest=snapshot_digest(result))
            if skills and function_name in {'get_skill_instructions','get_skill_reference'}:
                value = json.loads(result)
                field = 'instructions' if function_name == 'get_skill_instructions' else 'content'
                if not value.get(field) or value.get('skill_name') != arguments.get('skill_name'):
                    raise ValueError('Skill 读取未确认')
                proof['skill_name'] = value['skill_name']
                if field == 'content':
                    proof['reference_path'] = value['reference_path']
                recorded = proof
            else:
                recorded = safe(result)
            ledger.finish(code, ident, 'ok', recorded, True)
            successful.append(proof)
            record('tool', '工具返回', call_id=ident, 返回=recorded)
            return result
        except BaseException:
            blocked = True
            raise
        finally:
            http_trace.reset(token)
            for item in trace:
                entry = safe(dict(item, call_id=ident, node=code))
                with ledger.edit() as state:
                    state['http'].append(entry)
                record('http', '业务 HTTP', **entry)

    record('assembly', '装配 Agent', 资源=mounts, 模型=model_id, 预算=policy.model_dump())
    async with transport or httpx.AsyncHTTPTransport(retries=0) as upstream:
        async with httpx.AsyncClient(transport=Meter(), follow_redirects=False, trust_env=False) as http:
            client = AsyncOpenAI(base_url=base_url, api_key=api_key, http_client=http, max_retries=0)
            options = {} if provider_model is None else dict(role_map=provider_model.role_map,
                extra_body=provider_model.extra_body, temperature=provider_model.temperature,
                top_p=provider_model.top_p, max_completion_tokens=provider_model.max_completion_tokens)
            model = OpenAIChat(id=model_id, async_client=client, max_retries=0, **options)
            agent = Agent(name=code, model=model,
                          instructions=instructions, tools=tools or None, skills=skills,
                          tool_hooks=[hook], retries=0, telemetry=False)
            try:
                deadline = asyncio.get_running_loop().time() + policy.step_timeout_seconds
                async with asyncio.timeout_at(deadline):
                    run = await agent.arun(json.dumps(data, ensure_ascii=False), stream=False)
                if blocked or pending or not sequence or run.status.value.lower() != 'completed':
                    raise RuntimeError('原生执行未完成')
                result = validate(run.content, successful, record)
                record('validation', '输出校验通过')
                return result
            except Exception as exc:
                record('failure', '执行中止', 类型=type(exc).__name__, 预算或关联异常=blocked)
                raise RuntimeError('节点执行失败，禁止无依据重发') from exc


def build_workflow(ledger, expected_digest, connect, store, services):
    """Worker entry. Only trusted deployment services may resolve external bindings."""
    from agno.workflow import Step, StepOutput
    from judgment_agent.agents.resource_bindings import restore_and_mount
    from judgment_agent.core.execution_policy import ExecutionPolicy
    from judgment_agent.workflows.event_contract import validate_tree, resolve
    from judgment_agent.runtime.workflow_admission import plugin_tools

    state = ledger.get()
    snap = state['snapshot']
    if services is None or state['digest'] != expected_digest or snapshot_digest(snap) != expected_digest:
        raise ValueError('未接入受信服务或冻结摘要不符')
    if services.tenant_id != snap['tenant_id']:
        raise ValueError('作业租户与部署不符')
    nodes, contracts, groups = validate_tree(snap['tree'])
    from judgment_agent.tools.module_rules import authorized_bindings
    authorized_bindings(snap['tree'], services.binding_grants)
    values = {'request': snap['request']}

    def update(k, **fields):
        with ledger.edit() as current:
            row = current['steps'].setdefault(k, dict(节点=k, name=nodes[k]['node_name']))
            row.update(safe(fields))

    def execute(k, binding):
        port = contracts[k].get('output')
        if not port:
            raise ValueError(f'{k}：缺少结果名')
        plan = snap['plans'][k]
        if plan['binding'] != binding:
            raise ValueError('节点绑定与冻结规则不一致')
        is_function = binding['source'] == 'function'
        if is_function:
            fn = services.function(snap, nodes[k], plan)
        else:
            if binding['source'] not in ('analyst', 'module_rule'):
                raise ValueError('未授权执行类型')
            policy = ExecutionPolicy.model_validate(plan['policy'])
            schema = services.schemas.get(plan.get('output_schema'))
            if not isinstance(schema, OutputContract) and (schema is None or schema.model_config.get('extra') != 'forbid'):
                raise ValueError(f'{k}：缺少受信严格输出协议')
            decide = services.validate(snap, nodes[k], plan)
            if not callable(decide):
                raise ValueError(f'{k}：未提供业务裁决服务')

            def checked(raw, evidence, record):
                return check_output(raw, plan, services.schemas, evidence, decide, record)

        async def run(step_input):
            try:
                data, links = resolve(contracts, k, values)
                previous = ledger.get()['steps'].get(k, {})
                digest = snapshot_digest(data)
                if binding['source'] == 'analyst':
                    from judgment_agent.runtime.bound_dispatch import run_units
                    if previous and previous.get('input_digest') != digest:
                        raise ValueError('分析阶段输入漂移')
                    if not previous:
                        update(k, status='running', input=data, input_digest=digest, 上游=links, 结果名=port)
                    result = await run_units(ledger, nodes[k], snap, plan, data, services, connect, run_agent)
                    if safe(result) != result or (previous.get('status') == 'completed' and
                            previous.get('output_digest') != snapshot_digest(result)):
                        raise ValueError('分析汇聚结果不一致')
                    update(k, status='completed', output=result, output_digest=snapshot_digest(result), 校验='通过')
                    values[k] = result
                    return StepOutput(content=result)
                if not is_function:
                    scope = services.grants(snap, nodes[k])
                    if (scope['tenant'], scope['category'], scope['module']) != (
                            snap['tenant_id'], snap['category_id'], binding['module']):
                        raise ValueError('授权范围不符')
                    bundle = plan['resources']
                    with connect() as conn:
                        current, skills = restore_and_mount(conn, bundle, bundle['digest'], **scope)
                    agent = current['agent']
                    if agent and agent['model_ref'] != plan['model']['id']:
                        raise ValueError('模型绑定冲突')
                if is_function and plan.get('write'):
                    from judgment_agent.runtime.bound_dispatch import verified_write
                    if (binding['module'], binding['stage']) not in getattr(services,'write_grants',()):
                        raise ValueError('业务写入授权已撤销')
                    if previous:
                        if (previous.get('input_digest') != digest or 'output' not in previous or
                                snapshot_digest(previous['output']) != previous.get('output_digest')):
                            raise ValueError('未决写入缺少完整快照')
                        result = previous['output']
                    else:
                        result = await fn(data)
                        if result is None or safe(result) != result:
                            raise ValueError('业务提交内容不能安全冻结')
                        with ledger.edit() as current:
                            if k in current['steps']:
                                raise ValueError('写入已预占')
                            current['steps'][k] = dict(节点=k, name=nodes[k]['node_name'], status='pending',
                                input=safe(data), input_digest=digest, 上游=safe(links), 结果名=port,
                                output=result, output_digest=snapshot_digest(result))
                    scope = dict(tenant_id=snap['tenant_id'],event_id=snap['request']['event_id'],
                                 business_version=snap['request']['business_version'],module=binding['module'],
                                 stage=binding['stage'],unit_key=k)
                    trace = []
                    token = http_trace.set(trace)
                    try:
                        receipt = await verified_write(scope, result, *services.writer(snap,nodes[k],plan),
                                                       resume=bool(previous))
                    finally:
                        http_trace.reset(token)
                        with ledger.edit() as current:
                            current['http'].extend(safe(dict(item,node=k)) for item in trace)
                    update(k, status='completed', receipt=receipt, 校验='业务回执与独立回读一致')
                elif previous:
                    if previous.get('status') != 'completed' or previous.get('input_digest') != digest:
                        raise ValueError('未决步骤或输入漂移，禁止重发')
                    result = previous['output']
                    if snapshot_digest(result) != previous.get('output_digest'):
                        raise ValueError('已确认输出不完整')
                else:
                    update(k, status='running', input=data, input_digest=digest, 上游=links, 结果名=port)
                    if is_function:
                        result = await fn(data)
                    else:
                        tools, names = plugin_tools(services, snap, nodes[k], current,
                                                    plan.get('required_tools', []), policy)
                        if names != plan['tool_names']:
                            raise ValueError('授权工具清单发生变化')
                        model = services.model(snap, plan['model'])
                        if model.get('model_id') != plan['model']['model_id']:
                            raise ValueError('实际模型与冻结引用不符')
                        result = await run_agent(ledger=ledger, code=k, policy=policy, **model,
                            instructions=services.prompt(current, plan, data), data=data, tools=tools,
                            skills=skills, mounts=dict(agent=agent and {x:agent[x] for x in ('id','version')},
                            model=plan['model'], resources=[{x:r[x] for x in ('id','version','kind','digest')}
                            for r in current['resources']]), validate=checked, response_schema=schema)
                    if safe(result) != result:
                        raise ValueError('输出不可安全持久化，禁止截断恢复')
                    update(k, status='completed', output=result, output_digest=snapshot_digest(result), 校验='通过')
                values[k] = result
                return StepOutput(content=result, stop=nodes[k]['config'].get('stop') is True)
            except Exception as exc:
                if ledger.get()['steps'].get(k, {}).get('status') != 'completed':
                    update(k, status='failed', 校验=type(exc).__name__)
                raise
        return Step(name=k, executor=run, max_retries=0, skip_on_failure=False)

    def control(k, node, choices):
        decide = services.decision(snap, node)
        def evaluate(step_input):
            data, links = resolve(contracts, k, values)
            result, checks = decide(data)
            if (choices is None and type(result) is not bool) or (choices is not None and result not in choices):
                raise ValueError('控制结果无效')
            update(k, status='completed', input=data, 上游=links, output=result, 检查=checks)
            values[k] = result
            return result
        return evaluate

    return native_tree(nodes, groups, execute, control, ledger.rid, snap['flow_code'], store)


def native_tree(nodes, groups, execute, control, rid, name, store):
    """Build the validated tree with Agno containers; callers own leaf admission."""
    from agno.workflow import Workflow, Parallel, Steps, Condition, Router
    visited = set()

    def children(parent, slot='steps'):
        group = groups.get((parent, slot), {})
        return [make(group[pos]) for pos in sorted(group)]

    def make(k):
        visited.add(k)
        node = nodes[k]
        kind = node['node_type']
        if kind in ('Parallel', 'Steps'):
            items = children(k)
            if not items:
                raise ValueError('空编排容器')
            return Parallel(*items, name=k) if kind == 'Parallel' else Steps(name=k, steps=items)
        binding = node['config'].get('binding')
        if not binding or not binding.get('stage'):
            raise ValueError(f'{k}：缺少执行绑定')
        if kind == 'Step':
            return execute(k, binding)
        if kind == 'Condition':
            return Condition(name=k, evaluator=control(k, node, None), steps=children(k), else_steps=children(k,'else_steps'))
        if kind == 'Router':
            choices = children(k, 'choices')
            return Router(name=k, selector=control(k, node, {x.name for x in choices}), choices=choices)
        raise ValueError('当前部署不支持该节点类型')

    steps = children(None)
    if visited != set(nodes):
        raise ValueError('节点不可达或槽位不符')
    return Workflow(id=rid, name=name, db=store, telemetry=False, steps=steps)
