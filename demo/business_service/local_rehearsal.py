"""Explicit, read-only draft rehearsal. No live queue, publication or business writer."""
import asyncio
import json
from contextlib import contextmanager
from typing import Annotated, Literal
from pathlib import Path
from uuid import uuid4

from agno.workflow import Step, StepOutput
from pydantic import ConfigDict, Field, create_model

from demo.business_service.local_contract import local_rules
from demo.business_service.public_api import SCOPE
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.models.credentials import runtime_model
from judgment_agent.runtime.bound_step import check_output, native_tree, run_agent
from judgment_agent.runtime.event_live import Ledger
from judgment_agent.runtime.flow_console import load
from judgment_agent.tools.business_http import http_trace
from judgment_agent.runtime.output_contract import OutputContract
from judgment_agent.tools.module_rules import authorized_bindings, resolve_rules
from judgment_agent.workflows.event_contract import resolve, validate_tree


def stage_skills(stage):
    from judgment_agent.skills.resolver import mount_skills
    pins = stage.get('skills', {})
    return mount_skills(pins, allowed={'event-judgment'}, root=Path(__file__).parent / 'skills')


def skill_evidence(skills, evidence):
    if not skills:
        return True
    expected = set(skills.material) | {(key, None) for key in skills.get_skill_names()}
    actual = {(item['skill_name'], item.get('reference_path')) for item in evidence if 'skill_name' in item}
    return actual == expected


def check_availability(stage, value, successful):
    guard = stage.get('empty_when_unavailable')
    if guard and guard['tool'] in successful and value[guard['field']] != []:
        raise ValueError('数据覆盖检查未提供业务证据，禁止生成无依据结果')


def schema_for(stage):
    """Legacy field descriptions are only used when replaying older runs."""
    if 'output_schema' in stage:
        return OutputContract(stage['output_schema'])
    text = Annotated[str, Field(min_length=1, max_length=600, pattern=r'\S')]
    types = {'bool':bool, 'nullable_bool':bool | None, 'percent':Annotated[int, Field(ge=0,le=100)],
             'text':text, 'string':str, 'null':type(None),
             'empty':Annotated[list[str], Field(max_length=0)]}
    def field_type(spec):
        if isinstance(spec,dict):
            if 'enum' in spec:
                return Literal[tuple(spec['enum'])]
            if 'items' in spec:
                return list[Literal[tuple(spec['items'])]]
            return Annotated[list[text], Field(min_length=spec['min'],max_length=spec['max'])]
        return types[spec]
    return create_model('DraftOutput', __config__=ConfigDict(extra='forbid'),
                        **{k:(field_type(v), ...) for k,v in stage['fields'].items()})


def select(data, path):
    for key in path:
        data = data[key]
    return data


def prompts(conn, module, stage):
    ref = stage['agent_ref']
    row = conn.execute('''SELECT v.resources,v.model_ref FROM public.agent_version v JOIN public.agent a
        ON a.tenant_id=v.tenant_id AND a.id=v.agent_id WHERE v.tenant_id=%s AND v.agent_id=%s
        AND v.version=%s AND v.status='DRAFT' AND a.agent_type='GENERAL' AND a.category_id IS NULL''',
        (SCOPE[0],ref['id'],ref['version'])).fetchone()
    if not row or row['model_ref'] is not None or row['resources'] != stage['prompt_ids']:
        raise ValueError('草稿引用变化，需重新核对联调授权')
    refs = list(row['resources'])
    if 'local_prompt' in stage:
        refs.append(stage['local_prompt'])
    if not refs:
        raise ValueError('未绑定 Prompt')
    result = []
    for r in refs:
        resource = conn.execute('''SELECT v.config FROM public.capability_version v JOIN public.capability a
            ON v.tenant_id=a.tenant_id AND v.capability_id=a.id WHERE v.tenant_id=%s AND v.capability_id=%s
            AND v.version=%s AND a.module=%s AND a.enabled AND a.kind='PROMPT' AND v.status='DRAFT' ''',
            (SCOPE[0],r['id'],r['version'],module)).fetchone()
        if not resource or not resource['config'].get('instructions'):
            raise ValueError('联调 Prompt 不可用')
        result.append(resource['config']['instructions'])
    return result


@contextmanager
def function_trace(code):
    parent = http_trace.get()
    calls = []
    token = http_trace.set(calls)
    try:
        yield
    finally:
        http_trace.reset(token)
        if parent is not None:
            parent.extend(dict(call, node=code) for call in calls)


def coverage_tool(client, kind, values, digest):
    if kind not in {'history','market','graph'}:
        raise ValueError('未授权的取数工具')
    async def query() -> dict:
        """核实当前建档事件的数据覆盖情况，不提供预测或模拟数据。"""
        result = await asyncio.to_thread(client._request,'POST','/demo/event-library/query/'+kind,
            json_body=dict(event_id=SCOPE[1],version=SCOPE[2],coverage=True))
        if (result.get('tenant_id'),result.get('event_id'),result.get('version')) != SCOPE or (
                result.get('event_digest') != digest or result.get('kind') != kind or
                result.get('status') not in ('no_other_archived_event','not_in_snapshot')):
            raise ValueError('证据身份或范围变化')
        output = {k:result[k] for k in ('kind','status','source')}
        values[kind] = snapshot_digest(output)
        return output
    query.__name__ = kind
    return query


class IsolatedLedger(Ledger):
    """One invocation only. Never resume a paid run from transient evidence."""
    def __init__(self):
        super().__init__(None, str(uuid4()))
        self.state = dict(calls={},tools={},http=[],steps={})

    @contextmanager
    def edit(self, write=True):
        yield self.state


def resolve_control(stage, data):
    result = select(data, stage['path'])
    if stage.get('allow_negative_decision') is False and result is not True:
        raise ValueError('证据不足，无法确认否定结论')
    return result


def check_budget(rules, keys, limit):
    if sum(rules[key].policy.max_model_calls for key in keys) > limit:
        raise ValueError('超过本次联调总授权')


async def rehearse(connect, client, ledger, *, expected=None):
    from demo.business_service.local_contract import module_nodes
    cfg = local_rules()
    opts = cfg['rehearsal']
    tenant,eid,version = SCOPE
    request = dict(request_id=ledger.rid.removeprefix('debug-'),flow_code=cfg['flow_code'],version=opts['flow_version'],
                   event_id=eid,business_version=version)
    state = ledger.get()
    if state['steps'] or state['calls']:
        raise ValueError('禁止复用联调请求')
    with connect() as conn:
        flow = load(conn, request['flow_code'], request['version'])
        if expected is not None and expected != (flow['digest'],snapshot_digest(cfg)):
            raise ValueError('联调配置已变化')
        if flow['status'] != 'DRAFT' or flow['latest'] != request['version']:
            raise ValueError('流程版本变化')
        validate_tree(flow['nodes'])
        rows = module_nodes(flow['nodes'], cfg['module'])
        nodes, contracts, groups = validate_tree(rows)
        grants = {(cfg['module'],k):v['source'] for k,v in cfg['stages'].items()}
        keys = authorized_bindings(rows,grants)
        if keys != grants:
            raise ValueError('本地阶段授权不完整')
        rules = await asyncio.to_thread(resolve_rules,client.batch_rules,request,tenant=tenant,
                                        category=cfg['category_id'],keys=keys,authorized=grants)
        stages, resources = {}, {}
        for key,rule in rules.items():
            if rule.snapshot_id != snapshot_digest([SCOPE,cfg]) or rule.version != cfg['version']:
                raise ValueError('规则快照变化')
            stage = stages[key] = json.loads(rule.stage_json)
            if stage != dict(stage=key[1],**cfg['stages'][key[1]]):
                raise ValueError('规则与授权不符')
            if stage['source']=='module_rule':
                skills = stage_skills(stage)
                resources[key] = ([] if skills else prompts(conn,key[0],stage)),schema_for(stage),skills
    bindings = [row['config']['binding'] for row in rows if 'binding' in row['config']]
    check_budget(rules, [(b['module'],b['stage']) for b in bindings if b['source']=='module_rule'], opts['model_limit'])
    fallback = opts.get('on_model_exhausted')
    pause_codes = {n['node_code'] for n in rows if stages.get(
        (cfg['module'], n.get('config',{}).get('binding',{}).get('stage')), {}
    ).get('operation') == 'pause'}
    if fallback and fallback['route'] not in pause_codes:
        raise ValueError('未授权的异常去向')
    with ledger.edit() as current:
        current['model_limit'] = opts['model_limit']
    event_digest = None
    values = {'request':request}
    terminals = {}

    def stage_key(binding):
        return binding['module'],binding['stage']

    def collect(code):
        from judgment_agent.runtime.native_view import safe
        data,links = resolve(contracts,code,values)
        with ledger.edit() as state:
            state['steps'][code] = dict(节点=code,status='running',input=safe(data),上游=safe(links))
        return data,links

    def save(code,data,links,result):
        from judgment_agent.runtime.native_view import safe
        if safe(result) != result:
            raise ValueError('返回内容不可安全记录')
        with ledger.edit() as state:
            state['steps'].setdefault(code,{}).update(节点=code,status='completed',input=safe(data),
                上游=safe(links),output=result,output_digest=snapshot_digest(result))
        values[code] = result

    def control(code,node,choices):
        stage = stages[stage_key(node['config']['binding'])]
        if stage['operation'] not in ('select','insufficient'):
            raise ValueError('未授权控制操作')
        def evaluate(step_input):
            data,links = collect(code)
            if stage['operation'] == 'insufficient':
                missing = ['.'.join(p) for p in stage['required'] if select(data,p) in (None,[])]
                if not missing or choices is None:
                    raise ValueError('未配置完整证据裁决')
                result = stage['route']
            else:
                try:
                    result = resolve_control(stage, data)
                    if result is True and 'positive_route' in stage:
                        result = stage['positive_route']
                except ValueError as exc:
                    if stage.get('review_route') in (choices or ()):
                        result = stage['review_route']
                        save(code,data,links,result)
                        return result
                    with ledger.edit() as state:
                        state['steps'][code] = dict(节点=code,status='failed',input=data,上游=links,
                            动作=[dict(kind='failure',动作=str(exc))])
                    raise
            if (choices is None and type(result) is not bool) or (choices is not None and result not in choices):
                raise ValueError('分支无效')
            save(code,data,links,result)
            return result
        return evaluate

    def execute(code,binding):
        key = stage_key(binding)
        stage = stages[key]
        async def invoke(step_input):
            nonlocal event_digest
            if terminals:
                raise ValueError('已到达只读终点，禁止继续执行')
            data,links = collect(code)
            op = stage.get('operation')
            if op == 'event':
                with function_trace(code):
                    event = await asyncio.to_thread(client.event_version,eid,version)
                if (event['tenant_id'],event['event_id'],event['version']) != SCOPE:
                    raise ValueError('事件身份不符')
                event_digest = snapshot_digest(event)
                result = {k:event[k] for k in opts['fields']}
            elif op == 'validate':
                schema = resources[(key[0],stage['schema'])][1]
                result = schema.validate(data[stage['field']])
                with ledger.edit() as state:
                    state['steps'][code]['动作'] = [dict(kind='validation',动作='结构复核通过，未作正式业务裁决')]
            elif op == 'coverage':
                with function_trace(code):
                    result = {name:await coverage_tool(client,name,{},event_digest)() for name in stage['queries']}
            elif op in ('pause','stop'):
                result = terminals[code] = dict(route=code, action=op)
            elif op == 'select':
                result = select(data,stage['path'])
            elif key in resources:
                instructions,schema,skills = resources[key]
                if skills:
                    instructions = ['先用 get_skill_instructions 读取挂载技能，再并行调用 get_skill_reference 逐一读取所有资料。'
                                    '必须读取全部资料并调用所有指定业务工具，再输出 JSON。']
                proof = {}
                required = stage['required_tools']
                tools = [coverage_tool(client,t,proof,event_digest) for t in required]
                def validate(raw,evidence,record):
                    def confirmed(value,actual):
                        check_availability(stage, value, proof)
                        return (skill_evidence(skills,actual) and set(proof)==set(required)
                                and all(proof.get(x['name'])==x['digest'] for x in actual if 'skill_name' not in x))
                    def local_record(kind,title,**details):
                        record(kind,'本地证据摘要一致（非业务裁决）' if title=='业务裁决通过' else title,**details)
                    return check_output(raw,dict(output_schema=code,required_tools=required),{code:schema},
                                        evidence,confirmed,local_record)
                model = await asyncio.to_thread(runtime_model,connect,opts['model'])
                result = await run_agent(ledger=ledger,code=code,policy=rules[key].policy,model_id=model.id,
                    base_url=model.base_url,api_key=model.api_key,provider_model=model,
                    instructions=instructions+[opts['instructions'],json.dumps(required),json.dumps(schema.document,ensure_ascii=False)]
                        + ([stage['output_instruction']] if stage.get('output_instruction') else []),
                    data=data,tools=tools,skills=skills,mounts=dict(stage=stage['stage'],agent_ref=stage['agent_ref'],
                        skills=stage.get('skills',{}),tools=required,rule_version=rules[key].version,
                        prompt_ids=[] if skills else stage['prompt_ids']+[stage['local_prompt']] if 'local_prompt' in stage else stage['prompt_ids'],
                        output_fields=list(schema.document['properties'])),validate=validate,response_schema=schema)
            else:
                raise ValueError('未授权联调分支')
            save(code,data,links,result)
            return StepOutput(content=result,stop=code in terminals)
        return Step(name=code,executor=invoke,max_retries=0,skip_on_failure=False)

    workflow = native_tree(nodes,groups,execute,control,ledger.rid,request['flow_code'],None)
    run = await workflow.arun(input=request,stream=False)
    if run.status.value.lower()!='completed' or len(terminals)!=1 or client.write_requests:
        raise ValueError('未确认唯一只读终点')
    return next(iter(terminals.values()))


async def local_session(connect, ledger):
    """Serve only the three authenticated reads on an ephemeral loopback socket."""
    import secrets
    import socket
    import uvicorn
    from fastapi import FastAPI
    from demo.business_service.public_api import routes
    from judgment_agent.tools.business_http import BusinessHttpClient
    app = FastAPI(openapi_url=None)
    key = secrets.token_urlsafe(32)
    for route in routes(connect,key).routes:
        if route.path in {'/demo/internal/module-rules/batch-resolve','/demo/events/{event_id}/versions/{version}',
                          '/demo/event-library/query/{kind}'}:
            app.router.routes.append(route)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        server = uvicorn.Server(uvicorn.Config(app,access_log=False,log_level='error'))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        client = BusinessHttpClient('http://127.0.0.1:'+str(sock.getsockname()[1]),key,pilot=True)
        token = http_trace.set(ledger.state['http'])
        try:
            while not server.started:
                if task.done():
                    raise RuntimeError('本地服务未启动') from task.exception()
                await asyncio.sleep(0.01)
            return await rehearse(connect,client,ledger)
        finally:
            http_trace.reset(token)
            client.close()
            server.should_exit=True
            await task
