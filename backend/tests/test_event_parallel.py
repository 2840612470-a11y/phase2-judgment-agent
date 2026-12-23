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
        service._client = http
        yield service
        assert service.write_requests == 0


def frozen(client):
    return freeze_parallel(EventRequest(request_id=uuid4(), event_id='SAMPLE-CORN',
        flow_code='event-library', business_version='v1'), client)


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


def test_snapshot_guard(client):
    from judgment_agent.workflows.event_parallel import run_preview
    snap = frozen(client)
    snap['stages']['release']['redline'] = 0
    with pytest.raises(ValueError):
        asyncio.run(run_preview(snap, client))
