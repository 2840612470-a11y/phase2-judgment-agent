"""本地事件库联调：只允许固定样例，作业归属与快照双校验。"""
import asyncio
import re
from contextlib import asynccontextmanager
from uuid import UUID

from agno.db.postgres import PostgresDb
from agno.db.schemas.jobs import QueuedJob
from agno.os.job_queue import QueueConfig, QueueWorker, resolve_queue_store
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine

from judgment_agent.runtime.event_live import DEPLOY, Ledger, LiveRun, prepare
from judgment_agent.runtime.event_trials import EventRequest
from judgment_agent.runtime.native_view import safe
from judgment_agent.workflows.event_parallel import LABELS


class Submission(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID


def replay(job, state):
    if job['payload']['frozen']['digest'] != state['digest']:
        raise HTTPException(409, '作业与预算版本不符')
    steps = state['steps']
    edges = {'read': ['event_judge','graph_path'], 'event_judge':['initial_judge','release'],
             'graph_path':['initial_judge','release'], 'initial_judge':['release'], 'release':['route']}
    for key, row in steps.items():
        row['上游'] = [LABELS[k] for k in edges if key in edges[k] and k in steps] or ['冻结请求']
        row['下游'] = [LABELS[k] for k in edges.get(key, []) if k in steps] or ['未继续或已结束']
    calls = [a for group in state['calls'].values() for attempts in group.values() for a in attempts]
    failed = any(s['status'] == 'failed' for s in steps.values())
    result = steps.get('route', {}).get('output')
    outcome = '步骤失败，未放行' if failed else '未完成'
    if not failed and result and job['status'] == 'completed':
        outcome = '模拟去向：' + result
    return safe(dict(id=job['id'], status=job['status'], 业务状态=outcome, 正式写入=False,
        模型次数=len(calls), 规则=state['snapshot']['rules'], 编排=state['snapshot']['tree'],
        调用=dict(模型=state['calls'], 工具=state['tools']), HTTP=state['http'],
        步骤=[steps.get(k, dict(name=v, status='跳过' if k == 'initial_judge' and 'release' in steps else '未执行'))
            for k,v in LABELS.items()]))


def live_routes(client, connect, url):
    router = APIRouter(prefix='/api/event-live')
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    store = PostgresDb(db_engine=engine, db_schema='public', job_table='agno_jobs')
    queue = QueueConfig(durable=True, max_concurrency=1, max_attempts=1, timeout_seconds=600,
                        poll_interval=3, deployment_id=DEPLOY)
    limit = asyncio.Semaphore(1)

    def get(rid):
        if not re.fullmatch('event-[a-f0-9]{32}', rid):
            raise HTTPException(404)
        job = store.get_job(rid, strict=True)
        if job and (job['deployment_id'], job['user_id'], job['component_id'], job['session_id']) != (DEPLOY,'ops',rid,rid):
            raise HTTPException(404)
        return job

    def resolve(component_type, component_id, **kwargs):
        job = get(component_id)
        if component_type != 'workflow' or not job:
            raise ValueError('非本部署作业')
        return LiveRun(component_id, store, client, connect, limit, job['payload']['frozen']['digest']).build()

    worker = QueueWorker(resolve_queue_store(queue, store), resolve, queue)

    @asynccontextmanager
    async def lifespan(app):
        await worker.start()
        try:
            yield
        finally:
            await worker.stop()
            client.close()
            engine.dispose()

    def submit(body):
        rid = 'event-' + body.request_id.hex
        ledger = Ledger(connect, rid)
        with connect(write=True) as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (rid,))
            existing = get(rid)
            if existing:
                return dict(id=rid, status=existing['status'])
            if not c.execute('SELECT 1 FROM public.agno_sessions WHERE session_id=%s', (ledger.sid,)).fetchone():
                req = EventRequest(request_id=body.request_id, event_id='SAMPLE-CORN', business_version='v1', flow_code='event-library')
                ledger.create(prepare(req, client, connect))
            state = ledger.get()
            job = QueuedJob(id=rid, component_type='workflow', component_id=rid, session_id=rid,
                deployment_id=DEPLOY, user_id='ops', idempotency_key=rid,
                payload={'input':'SAMPLE-CORN','kwargs':{},'frozen':{'digest':state['digest']}})
            store.enqueue_job(job.to_dict(), max_depth=20)
            accepted = get(rid)
            if not accepted:
                raise HTTPException(503, '未受理，请保留原请求号')
            return dict(id=rid, status=accepted['status'])

    @router.post('/runs')
    async def start(body: Submission, request: Request):
        if request.headers.get('origin') != 'http://' + request.headers['host']:
            raise HTTPException(403)
        result = await asyncio.to_thread(submit, body)
        worker.wake()
        return result

    @router.get('/runs')
    def recent():
        with connect() as c:
            return c.execute("""SELECT id,status FROM public.agno_jobs WHERE deployment_id=%s AND user_id='ops'
                AND session_id=id AND component_id=id ORDER BY created_at DESC LIMIT 30""", (DEPLOY,)).fetchall()

    @router.get('/runs/{key}')
    def detail(key: str):
        try:
            rid = key if key.startswith('event-') else 'event-' + UUID(key).hex
        except ValueError:
            raise HTTPException(404) from None
        job = get(rid)
        if not job:
            raise HTTPException(404)
        return replay(job, Ledger(connect, rid).get())

    return router, lifespan
