import pytest
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.core.config import QueueConfig
from judgment_agent.auth.context import resolve_actor


@pytest.mark.parametrize('code', ['deepseek-v4-pro', 'qwen3.6-plus'])
def test_maas_selection(db, code, monkeypatch):
    import json
    from sqlalchemy import select
    monkeypatch.delenv('JUDGMENT_MAAS_API_KEY', raising=False)
    from judgment_agent.core.config import AppConfig
    from judgment_agent.core.seed import seed_demo
    from judgment_agent.core.tables import flow_run, metadata
    assert 'phase2.model_credential' not in metadata.tables
    from judgment_agent.models.maas import install_models, runtime_model
    from judgment_agent.models.registry import build_model
    from judgment_agent.runtime.engine import start_run
    config = AppConfig()
    args = dict(tenant_id='demo', user_id='ops', event_id='EVT-CORN-001', flow_code='corn-judgment', mode='dry-run', model_code=code)
    with db.session_factory() as session:
        seed_demo(session)
        install_models(session)
        session.commit()
    with pytest.raises(ValueError):
        start_run(db, config, **args)
    config.features.allow_real_model = True
    with pytest.raises(ValueError, match='密钥'):
        start_run(db, config, **args)
    monkeypatch.setenv('JUDGMENT_MAAS_API_KEY', 'fixture-secret')
    rid = start_run(db, config, **args)
    with db.engine.connect() as conn:
        snap = conn.scalar(select(flow_run.c.snapshot).where(flow_run.c.run_id == rid))
    assert 'fixture-secret' not in json.dumps(snap)
    spec = snap['agents']['classifier']['model']
    assert build_model(runtime_model(db, 'demo', spec), config).id == code
    assert 'fixture-secret' not in json.dumps(snap)
    with pytest.raises(ValueError):
        runtime_model(db, 'other', spec)


def test_wide_row(business_client):
    c = business_client.c
    path = '/demo/preview/run-123456abcdef'
    headers = business_client.headers
    body = {'node':'start','unit':'node:start','result':{'event':business_client.read_event('EVT-CORN-001')}}
    assert c.post(path, headers=headers, json=body).is_success
    assert c.post(path, headers=headers, json=body).is_success
    assert len(c.get(path, headers=headers).json()['changes']) == 1
    assert c.post(path, headers=headers, json=dict(body,node='unknown')).status_code == 422
    assert c.get(path).status_code == 401


def test_scope(db):
    q = JobQueue(db, QueueConfig())
    for key in ['other', 'mine']:
        q.enqueue(run_id=key, node_id='start', unit_key='start', payload={}, idempotency_key=key)
    assert [j.run_id for j in q.claim(run_id='mine')] == ['mine']
    assert [j.run_id for j in q.claim()] == ['other']


def test_unconfigured_token(monkeypatch):
    monkeypatch.delenv('DEMO_API_TOKEN', raising=False)
    with pytest.raises(PermissionError):
        resolve_actor('ops', None)


def test_live_page(db, business_client, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from judgment_agent.api.routes import create_router
    from judgment_agent.core.config import AppConfig
    from judgment_agent.core.seed import seed_demo
    from judgment_agent.runtime import worker
    monkeypatch.setenv('DEMO_API_TOKEN', 'test-only')
    monkeypatch.setattr(worker, '_client_for', lambda config: business_client)
    with db.session_factory() as s:
        seed_demo(s)
        s.commit()
    app = FastAPI()
    app.include_router(create_router(db, AppConfig()))
    c = TestClient(app, headers={'X-Demo-User': 'ops', 'X-Demo-Token': 'test-only'})
    path = '/demo/runs/' + c.post('/demo/runs', json={'event_id':'EVT-CORN-001','mode':'dry-run'}).json()['run_id']
    assert c.post(path+'/advance?single_batch=true').json()['processed'] == 1
    assert c.get(path).json()['status'] == 'running'
    assert c.post(path+'/advance').status_code == 200
    w = c.get(path).json()['waits'][0]
    assert w['kind'] == 'report'
    partial = {'agent':'market_analyst', 'analyst_id':'market_1', 'topic_nos':[1]}
    assert c.post(path+'/reports', json={'wait_id':w['wait_id'], 'reports':[partial]}).is_success
    assert c.get(path).json()['waits'][0]['status'] == 'pending'
    assert c.post(path+'/reports',json={'wait_id':w['wait_id'],'reports':[{'agent':'market_analyst','analyst_id':'market_1'},{'agent':'data_analyst','analyst_id':'data_1'}]}).is_success
    assert c.post(path+'/advance').is_success
    data = c.get(path).json()
    assert data['handoff_status'] == 'READY_FOR_REPORT'
    assert data['state']['outputs']['start']['event']
    assert business_client.write_requests == 0
    form = data['state']['outputs']['assemble_forms']['form']
    assert len(form) == 8 and all(form.values())
    assert len(form['analyst_results']) == len(form['dispatch_log']) == 6


def test_task_key_is_scoped():
    from judgment_agent.runtime.queue import make_idempotency_key
    def key(task):
        return make_idempotency_key('demo', 'v1', 'unit', event_id='E', task_id=task, node_id='analysis')
    assert key('A') == key('A') != key('B')


def test_resume_done_then_parallel(db, business_client, monkeypatch):
    from threading import Barrier
    from agno.agent import Agent
    from judgment_agent.core.config import AppConfig
    from judgment_agent.core.seed import seed_demo
    from judgment_agent.runtime.engine import start_run
    from judgment_agent.runtime.worker import run_once
    from sqlalchemy import text
    with db.session_factory() as s:
        seed_demo(s)
        s.commit()
    config = AppConfig()
    rid = start_run(db, config, tenant_id='demo', user_id='ops', event_id='EVT-CORN-001',
                    flow_code='corn-judgment', mode='dry-run')
    queue = JobQueue(db, config.queue)
    job, = queue.claim(run_id=rid)
    assert queue.complete(job.job_id, {'event': {'id': 'E'}}, lease=job.leased_until)
    # 模拟 complete 后、推进前退出；两个分支须重叠，不靠耗时猜并行。
    gate = Barrier(2, timeout=10)
    original = Agent.arun
    async def meet(self, *args, **kwargs):
        import asyncio
        await asyncio.to_thread(gate.wait)
        return await original(self, *args, **kwargs)
    monkeypatch.setattr(Agent, 'arun', meet)
    assert run_once(db, config, client=business_client, run_id=rid) == 2
    with db.engine.connect() as conn:
        state = conn.scalar(text('SELECT state FROM phase2.flow_run WHERE run_id=:r'), {'r':rid})
    assert {'classify', 'graph_path'} <= state['outputs'].keys()
    assert state['outputs']['start']['event']['id'] == 'E'
