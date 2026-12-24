import json
from contextlib import contextmanager

import httpx
import pytest


def test_standard_output_contract():
    from judgment_agent.runtime.output_contract import OutputContract, parse_output
    schema = OutputContract(dict(type='object', properties=dict(value=dict(
        type='string', pattern='^[A-Z]+$')), required=['value'], additionalProperties=False))
    assert parse_output('```json\n{"value":"ABC"}\n```', schema) == {'value':'ABC'}
    for raw in ['{}','{"value":"123"}','{"value":"A","value":"A"}',
                '{"value":"A","extra":0}', 'prefix {"value":"ABC"}', '{"value":NaN}']:
        with pytest.raises(ValueError):
            parse_output(raw,schema)


@pytest.mark.asyncio
@pytest.mark.parametrize('modes,success', [
    (['503','invalid','valid'], True), (['invalid']*3, False),
    (['timeout','valid'], True), (['401'],False), (['wrapped'],True)])
async def test_model_response_retries(modes,success):
    from demo.business_service.local_rehearsal import IsolatedLedger
    from judgment_agent.runtime.bound_step import run_agent
    from judgment_agent.core.execution_policy import ExecutionPolicy
    from judgment_agent.runtime.output_contract import OutputContract, parse_output
    schema=OutputContract(dict(type='object', properties=dict(x=dict(type='integer')),
                               required=['x'], additionalProperties=False))
    ledger=IsolatedLedger()
    sent=[]
    def respond(req):
        mode=modes[len(sent)]
        sent.append(req.content)
        if mode=='timeout':
            raise httpx.ReadTimeout('timeout')
        if mode.isdigit():
            return httpx.Response(int(mode),json={})
        raw={'invalid':'{"x":"1"}','valid':'{"x":1}','wrapped':'```json\n{"x":1}\n```'}[mode]
        return httpx.Response(200,json=dict(id='x',model='fixture',created=1,object='chat.completion',
            choices=[dict(index=0,message=dict(role='assistant',content=raw),finish_reason='stop')]))
    run=run_agent(ledger=ledger,code='unit',policy=ExecutionPolicy(max_model_calls=1,max_retries=2),
        model_id='fixture',base_url='https://example.invalid/v1',api_key='test-only',
        transport=httpx.MockTransport(respond),instructions=['test'],data={},tools=[],skills=None,
        mounts={},response_schema=schema,validate=lambda raw,*_:parse_output(raw,schema))
    if success:
        assert await run == {'x':1}
    else:
        with pytest.raises(RuntimeError):
            await run
    assert len(sent)==len(modes) and len(set(sent))==1
    attempts=ledger.state['calls']['unit']['model:1']
    assert len(attempts)==len(sent)
    assert [a['status'] for a in attempts]==['invalid']*(len(sent)-1)+['ok' if success else 'invalid']


def test_retry_budget_is_shared_without_resetting_normal_rounds():
    from demo.business_service.local_rehearsal import IsolatedLedger
    from judgment_agent.core.execution_policy import ExecutionPolicy
    ledger=IsolatedLedger()
    ledger.state['snapshot']={'offer':{'model_limit':2}}
    policy=ExecutionPolicy(max_model_calls=1,max_retries=2)
    for _ in range(2):
        ledger.reserve('x','model:1','d',policy)
        ledger.finish('x','model:1','invalid')
    for key in ('x','y'):
        with pytest.raises(ValueError,match='上限'):
            ledger.reserve(key,'model:1','d',policy)


def test_output_checks_are_independent():
    from pydantic import BaseModel, ConfigDict
    from judgment_agent.runtime.bound_step import check_output
    class Reply(BaseModel):
        model_config = ConfigDict(extra='forbid')
        score: int
    spec = dict(output_schema='result', required_tools=['read'])
    seen = []
    def decide(value, evidence):
        seen.append(value)
        return value['score'] > 0
    def check(raw, evidence):
        return check_output(raw, spec, {'result':Reply}, evidence, decide, lambda *a, **kw: None)
    proof = [{'name':'read','call_id':'abc'}]
    for raw in ['{"score":"3"}', '{"score":2,"other":3}', '{"score":3,"score":2}']:
        with pytest.raises(ValueError):
            check(raw, proof)
    with pytest.raises(ValueError):
        check('{"score":2}', [])
    assert not seen
    with pytest.raises(ValueError):
        check('{"score":0}', proof)
    assert check('{"score":4}', proof) == {'score':4}


def test_contract_renaming_and_exclusive_outputs():
    from judgment_agent.workflows.event_contract import resolve, verify
    contracts = {'renamed': {'inputs': ['request'], 'output': 'port'},
                 'consumer': {'inputs': ['port', 'extra?'], 'output': 'result'},
                 'optional': {'inputs': ['request'], 'output': 'extra'}}
    verify(contracts)
    data, links = resolve(contracts, 'consumer', {'renamed': 0})
    assert data == {'port': 0} and not links[1]['已接收']
    with pytest.raises(ValueError):
        resolve(contracts, 'consumer', {})
    contracts['other'] = dict(contracts['renamed'])
    with pytest.raises(ValueError):
        verify(contracts)
    verify(contracts, exclusive=[{'renamed', 'other'}])
    assert resolve(contracts, 'consumer', {'other': 1})[1][0]['来源节点'] == 'other'
    with pytest.raises(ValueError):
        resolve(contracts, 'consumer', {'other': 1, 'renamed': 2})
    with pytest.raises(ValueError):
        verify({'a': {'inputs': ['b'], 'output': 'a'}, 'b': {'inputs': ['a'], 'output': 'b'}})


@pytest.mark.asyncio
@pytest.mark.parametrize('limit,use_tool,expected', [(2, True, 2), (1, True, 1), (1, False, 1), (2,True,3)])
async def test_native_loop(limit, use_tool, expected):
    from judgment_agent.runtime.bound_step import run_agent
    from judgment_agent.runtime.event_live import Ledger, ExecutionPolicy
    from judgment_agent.tools.business_http import http_trace
    state = dict(calls={}, tools={}, steps={}, http=[])
    class Memory(Ledger):
        @contextmanager
        def edit(self, write=True):
            yield state
    calls, tools = [], []
    def lookup(key: str) -> str:
        tools.append(key)
        http_trace.get().append(dict(method='GET', path='/fixture', status=200))
        return 'answer'
    def respond(req):
        calls.append(json.loads(req.content))
        message = dict(role='assistant', content='{"ok":true}')
        if expected==3 and len(calls)==2:
            return httpx.Response(503,json={})
        if use_tool and len(calls) == 1:
            message.update(content=None, tool_calls=[dict(id='t1', type='function', function=dict(name='lookup', arguments='{"key":"a"}'))])
        return httpx.Response(200, json=dict(id='x', object='chat.completion', created=1, model='fixture', choices=[dict(index=0, message=message, finish_reason='tool_calls' if 'tool_calls' in message else 'stop')]))
    args = dict(ledger=Memory(None, 'r'), code='renamed', policy=ExecutionPolicy(max_model_calls=limit),
                model_id='fixture', base_url='https://example.invalid/v1', api_key='test-only',
                transport=httpx.MockTransport(respond), instructions='respond', data={'x': 1},
                tools=[lookup], skills=None, mounts={}, validate=lambda raw, evidence, record: json.loads(raw))
    if use_tool and limit == 1:
        with pytest.raises(RuntimeError):
            await run_agent(**args)
    else:
        assert await run_agent(**args) == {'ok': True}
    assert len(calls) == expected and tools == (['a'] if use_tool else [])
    assert sum(map(len,state['calls']['renamed'].values())) == expected
    if use_tool:
        assert state['http'][0]['call_id'] == 't1'
    assert 'test-only' not in str(state)


@pytest.mark.asyncio
async def test_worker_assembly_and_rename():
    from judgment_agent.runtime.bound_step import build_workflow
    from judgment_agent.core.snapshot import snapshot_digest
    from judgment_agent.runtime.event_live import Ledger
    from judgment_agent.agents.resource_bindings import freeze_resources
    from test_resource_bindings import DB
    from contextlib import nullcontext
    from types import SimpleNamespace
    scope = dict(tenant='t', category='c', module='m', permitted={'opaque'})
    bundle = freeze_resources(DB(), {'resources': [{'id':'opaque','version':7}]}, **scope)
    binding = dict(source='module_rule', module='m', stage='s')
    node = dict(node_code='renamed', node_name='test', node_type='Step', parent_code=None, position=1,
                slot='steps', config={'binding':binding}, contract={'inputs':['request'],'output':'port'})
    snap = dict(tree=[node], request={'id':'x'}, flow_code='flow', tenant_id='t', category_id='c',
                plans={'renamed':dict(binding=binding, resources=bundle, policy={}, model={'id':'fixture','version':2})})
    state = dict(snapshot=snap, digest=snapshot_digest(snap), calls={}, tools={}, steps={}, http=[])
    class Memory(Ledger):
        @contextmanager
        def edit(self, write=True):
            yield state
    sent = []
    def respond(req):
        sent.append(req)
        return httpx.Response(200,json=dict(id='x',object='chat.completion',created=1,model='fixture',choices=[dict(index=0,message=dict(role='assistant',content='{"ok":true}'),finish_reason='stop')]))
    from pydantic import BaseModel, ConfigDict
    class Result(BaseModel):
        model_config = ConfigDict(extra='forbid')
        ok: bool
    snap['plans']['renamed']['output_schema'] = 'test'
    state['digest'] = snapshot_digest(snap)
    snap['plans']['renamed']['model'] = dict(id='resource', model_id='fixture', revision=2, credential_revision=1)
    snap['plans']['renamed']['tool_names'] = []
    state['digest'] = snapshot_digest(snap)
    services = SimpleNamespace(tenant_id='t', binding_grants={('m','s'):'module_rule'},
        schemas={'test':Result}, grants=lambda *a:dict(**scope,allowed_skills=set()),
        model=lambda *a:dict(model_id='fixture',api_key='test-only',base_url='https://example.invalid/v1',transport=httpx.MockTransport(respond)),
        validate=lambda *a:lambda value, evidence: value['ok'], prompt=lambda *a:'respond')
    def build():
        return build_workflow(Memory(None,'r'), state['digest'], lambda:nullcontext(DB()), None, services)
    for _ in range(2):
        run = await build().arun('x',stream=False)
        assert run.status.value.lower() == 'completed'
    assert len(sent) == 1 and state['steps']['renamed']['output'] == {'ok':True}
    node['contract'] = {}
    state['digest'] = snapshot_digest(snap)
    with pytest.raises(ValueError):
        build()
    assert len(sent) == 1
