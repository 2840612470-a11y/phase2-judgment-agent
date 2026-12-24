from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from demo.business_service.public_api import routes, SCOPE


def test_review_uses_referenced_schema_and_strict_input_without_mutation():
    from demo.business_service.local_console import field_review
    stages = dict(origin=dict(fields=dict(value='percent', label='text')))
    rule = dict(operation='validate', schema='origin', field='data')
    row = dict(input=dict(data=dict(value='85', extra=True)))
    review = field_review(row, rule, stages)
    assert review['schema'] == 'origin'
    assert set(review['errors']) == {'value', 'label', 'extra'}
    assert 'output' not in row
    assert field_review(row, rule, {}) is None


def test_function_http_trace_is_scoped_even_on_failure():
    from demo.business_service.local_rehearsal import function_trace, http_trace
    trace = []
    token = http_trace.set(trace)
    try:
        with pytest.raises(ValueError), function_trace('unit'):
            http_trace.get().append(dict(path='/read'))
            raise ValueError
        assert http_trace.get() is trace
        assert trace == [dict(path='/read', node='unit')]
    finally:
        http_trace.reset(token)


def test_review_route_keeps_completed_steps_and_only_records_debug_intent():
    from demo.business_service.local_console import offer,record_failure,field_review
    cfg=offer()
    assert cfg['stages']['graph_path']['policy']['max_retries']==2
    assert cfg['model_limit']==8
    row=dict(status='completed',output={'x':1})
    state=dict(snapshot=dict(offer=cfg),steps=dict(done=row,failed=dict(status='running',动作=[dict(重试耗尽=True)])))
    record_failure(state,'RuntimeError')
    assert state['status']=='failed' and state['result']['route']=='human_confirm'
    assert state['result']['reason']=='判别失败' and state['steps']['failed']['status']=='failed'
    assert row==dict(status='completed',output={'x':1})
    review=field_review(dict(input={'impact_path':dict(paths=[],reason=' ')}),
                        cfg['stages']['check_path'],cfg['stages'])
    assert review['errors']=={'reason':'pattern'}


def test_paid_console_rejects_unconfirmed_and_changed_scope():
    from demo.business_service.local_console import install_console, offer
    app = FastAPI()
    def forbidden(*args, **kwargs):
        raise AssertionError('rejected requests must not execute')
    install_console(app, forbidden, 'fixture')
    with TestClient(app) as client:
        path = '/api/local-debug/runs'
        body = dict(**offer(), request_id=str(uuid4()), digest='d'*64, confirmed=True)
        headers = {'Origin':'http://testserver', 'X-Editor':'fixture'}
        assert client.post(path,json=body).status_code == 403
        assert client.post(path,json=dict(body,confirmed=False),headers=headers).status_code == 422
        for bad in [dict(version=999),dict(event_id='other'),dict(model='other'),dict(flow_code='other')]:
            assert client.post(path,json=dict(body,**bad),headers=headers).status_code == 409


def test_no_sample_policy_for_archived_request():
    app = FastAPI()
    app.include_router(routes(None, 'fixture'))
    with TestClient(app) as client:
        res = client.post('/demo/internal/module-rules/batch-resolve', headers={'Authorization':'Bearer fixture'},
            json=dict(request_id=str(uuid4()), event_id=SCOPE[1], business_version=SCOPE[2],
                      flow_code='event-library', scopes=[dict(module='event_library', stages=['event_judge'])]))
        assert res.status_code == 409


def test_missing_data_cannot_become_risk_or_path():
    from demo.business_service.local_rehearsal import schema_for
    from demo.business_service.local_contract import local_rules
    stages = local_rules()['stages']
    judge = schema_for(stages['event_judge'])
    row = dict(relevant=True, direction='BULL', reason='依据', risk_level=None,confidence=70,
               category='供给',content_type='数据型',relevance_dimensions=['获取难度'],
               entities=[],topic='',reading='',matches=[],risk_evidence='缺少行情')
    judge.validate(row)
    with pytest.raises(ValueError):
        judge.validate(dict(row, risk_level='中风险'))
    graph = schema_for(stages['graph_path'])
    from demo.business_service.local_rehearsal import check_availability
    graph.validate(dict(paths=[],reason='无'))
    with pytest.raises(ValueError):
        graph.validate(dict(paths=['a']*4,reason='无'))
    with pytest.raises(ValueError):
        check_availability(stages['graph_path'],dict(paths=['invented'],reason='无'),{'graph':'digest'})


def test_missing_stage_source_is_not_authorized():
    from judgment_agent.tools.module_rules import resolve_rules
    keys = {('m','s'):'function'}
    def fetch(body):
        return dict(tenant_id='t', category_id='c', event_id='e', business_version='b', snapshot_id='a',
                    modules=[dict(module='m', version='v', stages=[dict(stage='s',source='module_rule')])])
    with pytest.raises(ValueError):
        resolve_rules(fetch, dict(request_id='r',flow_code='f',event_id='e',business_version='b'),
                      tenant='t',category='c',keys=keys,authorized=keys)


def test_module_projection_uses_configured_stage_and_ancestors():
    from demo.business_service.local_contract import module_nodes
    nodes = [
        dict(node_code='root',parent_code=None,node_type='Parallel',config={}),
        dict(node_code='a',parent_code='root',node_type='Step',config={'binding':{'module':'m'}}),
        dict(node_code='b',parent_code=None,node_type='Step',config={'binding':{'module':'other'}}),
    ]
    assert module_nodes(nodes,'m') == nodes[:2]
    nodes[1]['parent_code']='b'
    with pytest.raises(ValueError):
        module_nodes(nodes,'m')


def test_local_limit_is_shared_by_parallel_steps():
    from demo.business_service.local_rehearsal import check_budget
    from types import SimpleNamespace
    rules = {key:SimpleNamespace(policy=SimpleNamespace(max_model_calls=n)) for key,n in enumerate([2,2,1])}
    check_budget(rules, list(rules), 5)
    with pytest.raises(ValueError):
        check_budget(rules, list(rules), 4)


def test_local_missing_evidence_cannot_end_as_unrelated():
    from demo.business_service.local_contract import local_rules
    from demo.business_service.local_rehearsal import resolve_control
    rule = local_rules()['stages']['relevant']
    for answer in (False, None):
        with pytest.raises(ValueError, match='证据不足'):
            resolve_control(rule, {'checked_classification':{'relevant':answer,'risk_level':None},'checked_path':{'paths':[]}})
    assert resolve_control(rule, {'checked_classification':{'relevant':True,'risk_level':None}}) is True


def test_native_skill_evidence_and_output_contract():
    from demo.business_service.local_contract import local_rules
    from demo.business_service.local_rehearsal import stage_skills, schema_for, skill_evidence
    stage = local_rules()['stages']['event_judge']
    skills = stage_skills(stage)
    assert skills.get_skill_names() == ['event-judgment']
    assert {t.name for t in skills.get_tools()} == {'get_skill_instructions','get_skill_reference'}
    assert len(skills.material) == 5
    assert not skill_evidence(skills, [])
    assert stage_skills({}) is None
    schema = schema_for(stage)
    assert len(schema.document['properties']['category']['enum']) == 8
    assert 'confidence' in schema.document['properties']


@pytest.mark.asyncio
async def test_native_reference_loop_records_proofs_without_prompt_text():
    import json
    import httpx
    from demo.business_service.local_contract import local_rules
    from demo.business_service.local_rehearsal import stage_skills, skill_evidence, IsolatedLedger
    from judgment_agent.runtime.bound_step import run_agent
    from judgment_agent.core.execution_policy import ExecutionPolicy

    skills = stage_skills(local_rules()['stages']['event_judge'])
    ledger = IsolatedLedger()
    def respond(req):
        body = json.loads(req.content)
        msg = dict(role='assistant', content='{}')
        if not any(m['role']=='tool' for m in body['messages']):
            items = [dict(skill_name='event-judgment')] + [
                dict(skill_name=k,reference_path=p) for k,p in skills.material]
            msg.update(content=None,tool_calls=[dict(id=str(i),type='function',function=dict(
                name='get_skill_reference' if i else 'get_skill_instructions',
                arguments=json.dumps(arg))) for i,arg in enumerate(items)])
        return httpx.Response(200,json=dict(id='r',model='fixture',created=1,object='chat.completion',
            choices=[dict(index=0,message=msg,finish_reason='tool_calls' if 'tool_calls' in msg else 'stop')]))
    result = await run_agent(ledger=ledger,code='any',policy=ExecutionPolicy(),model_id='fixture',
        base_url='https://example.invalid/v1',api_key='test-only',transport=httpx.MockTransport(respond),
        instructions=['test'],data={},tools=[],skills=skills,mounts={},
        validate=lambda raw,evidence,record:skill_evidence(skills,evidence))
    assert result
    assert '上游事件理解' not in json.dumps(ledger.state,ensure_ascii=False)
