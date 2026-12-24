import asyncio
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from demo.business_service.public_api import routes
from judgment_agent.tools.business_http import BusinessHttpClient
from judgment_agent.runtime.event_trials import EventRequest, freeze_parallel


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes(None, 'local'))
    service = BusinessHttpClient('http://testserver', 'local')
    service.close()
    with TestClient(app, headers={'Authorization': 'Bearer local'}) as http:
        from demo.event_apps import EVENT_SCOPE
        service.preview_scope = EVENT_SCOPE
        service._client = http
        yield service
        assert service.write_requests == 0


def frozen(client):
    return freeze_parallel(EventRequest(request_id=uuid4(), event_id='SAMPLE-CORN',
        flow_code='event-library', business_version='v1'), client)


def test_local_archived_event_scope(client):
    from judgment_agent.tools.business_http import BusinessHttpError
    request = dict(request_id=str(uuid4()), flow_code='event-library', event_id='EVT-CORN-001',
                   business_version='v1', scopes=[dict(module='event_library', stages=[
                       'read','event_judge','graph_path','relevant','initial_judge','release',
                       'release_route','approve','needs_human','stop'])])
    # An archived event must never fall back to the legacy sample flow.
    with pytest.raises(BusinessHttpError, match='409'):
        client.batch_rules(request)
    from demo.business_service.local_contract import local_rules
    cfg = local_rules()
    request.update(flow_code=cfg['flow_code'],
                   scopes=[dict(module=cfg['module'], stages=list(cfg['stages']))])
    rules = client.batch_rules(request)
    assert rules['modules'][0]['execution_policy']['max_retries'] == 2
    stages = {r['stage']:r for r in rules['modules'][0]['stages']}
    assert set(stages) == set(request['scopes'][0]['stages'])
    assert stages['event_judge']['agent_ref'] == {'id':'event_judge','version':1}
    assert 'model_ref' not in stages['event']
    assert stages['graph_path']['output_schema']['additionalProperties'] is False
    request['scopes'][0]['stages'].append('unknown')
    with pytest.raises(BusinessHttpError):
        client.batch_rules(request)


def test_batch(client):
    snap = frozen(client)
    assert set(snap['stages']) == {'event_judge', 'graph_path', 'initial_judge', 'release'}
    assert snap['stages']['initial_judge']['policy']['max_model_calls'] == 1
    assert snap['stages']['release']['redline'] == 80
    url = '/demo/internal/module-rules/batch-resolve'
    client._client.headers.clear()
    assert client._client.post(url, json={}).status_code == 403


@pytest.mark.parametrize('case,expected,attempts', [('normal','进研判',1), ('low','待确认',0),
    ('unrelated','不研判',0), ('bad','待确认',3), ('empty','待确认',1), ('limit','待确认',0)])
def test_workflow(client, case, expected, attempts):
    from judgment_agent.workflows.event_parallel import run_preview, sample_reply
    from judgment_agent.core.snapshot import snapshot_digest
    snap = frozen(client)
    if case == 'limit':
        snap['stages']['event_judge']['policy']['max_model_calls'] = 1
        snap.pop('digest')
        snap['digest'] = snapshot_digest(snap)
    seen = []
    both = asyncio.Event()

    async def invoke(code, data):
        seen.append(code)
        if code in ('judge', 'graph'):
            if {'judge', 'graph'} <= set(seen):
                both.set()
            await asyncio.wait_for(both.wait(), 3)
        if code == 'graph':
            assert '分类' not in data and '事件理解' not in data
        raw = await sample_reply(code, data)
        if code == 'judge' and case == 'low':
            raw['事件理解']['置信度'] = 60
        if code == 'judge' and case == 'unrelated':
            raw['事件理解'].update(相关性结论='不相关', 相关维度=[])
        if code == 'trend' and case == 'bad':
            raw['走向'] = '上涨'
        if code == 'graph' and case == 'empty':
            raw.update(图谱位置=[], 影响路径=[])
        return raw

    result = asyncio.run(run_preview(snap, client, invoke))
    assert result['模拟去向'] == expected and seen.count('trend') == attempts
    assert seen.count('judge') == seen.count('graph') == 1 and 'match' not in seen
    if case == 'limit':
        assert 'risk' not in seen
    assert result['步骤'][-1]['编号'] == 'route'
    assert result['正式写入'] is False


def test_preview_api(client):
    from judgment_agent.runtime.event_trials import preview_router
    app = FastAPI()
    app.include_router(preview_router(client))
    c = TestClient(app)
    url = '/api/event-library/preview'
    assert c.post(url).status_code == 403
    res = c.post(url, headers={'Origin': 'http://testserver', 'X-Pilot': 'v3'})
    assert res.status_code == 200
    data = res.json()
    assert data['预演'] and data['模拟去向'] == '进研判'
    assert data['步骤'][1]['记录']['预算']['模型实发'] == 0


def test_contract_progress(client):
    from judgment_agent.workflows.event_parallel import preview_contracts
    from judgment_agent.workflows.event_parallel import run_preview
    events = []
    contracts = preview_contracts()
    contracts['classify']['output'] = 'custom_result'
    for row in contracts.values():
        row['inputs'] = [x.replace('classification', 'custom_result') for x in row['inputs']]
    result = asyncio.run(run_preview(frozen(client), client, contracts=contracts,
        notify=lambda k,r: events.append((k,r['status']))))
    assert events[0] == ('read','running') and events[-1] == ('route','completed')
    rows = {s['编号']:s['记录'] for s in result['步骤']}
    link = rows['initial_judge']['上游'][1]
    assert link['结果名'] == 'custom_result' and link['内容'] == rows['event_judge']['output']
    assert {x['接收节点'] for x in rows['event_judge']['下游']} == {'relevance','initial_judge','release'}
    assert result['通过步数'] == 6


def test_snapshot_guard(client):
    from judgment_agent.workflows.event_parallel import run_preview
    snap = frozen(client)
    snap['stages']['release']['redline'] = 0
    with pytest.raises(ValueError):
        asyncio.run(run_preview(snap, client))
