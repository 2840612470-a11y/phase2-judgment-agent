"""Loopback-only V3 integration pilot. Never publish a report."""
import asyncio
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

import httpx
from agno.db.postgres import PostgresDb
from agno.db.schemas.jobs import QueuedJob
from agno.os.job_queue import QueueConfig, QueueWorker, resolve_queue_store
from agno.workflow import Step, StepOutput, Workflow
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from starlette.middleware.trustedhost import TrustedHostMiddleware

from judgment_agent.agents.factory import describe_mounts
from judgment_agent.core.config import load_config, load_env_file, require_env
from judgment_agent.core.db import create_db
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.core.tables import flow_run
from judgment_agent.validators.contracts import ClassificationResult, InitialJudgeResult
from judgment_agent.workflows.assembly import assemble_agents, freeze_agents

KEY = {'tenant_id': 'demo', 'flow_code': 'corn-judgment', 'version': 3}
EVENT = 'EVT-CORN-001'
MODE = 'native-pilot'
FIELDS = {'classify': 'classification', 'graph_path': 'impact_path', 'initial_judge': 'trend'}
EVENT_KEYS = {'event_id','title','description','variety','category','version','source','subject','region'}


class Impact(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    path: list[str] = Field(min_length=2, max_length=10)
    reason: str = Field(min_length=1)


SCHEMAS = {'classify': ClassificationResult, 'graph_path': Impact, 'initial_judge': InitialJudgeResult}


def checked(code, content):
    if isinstance(content, BaseModel):
        content = content.model_dump()
    if isinstance(content, str):
        content = json.loads(content)
    value = SCHEMAS[code].model_validate(content, strict=True).model_dump()
    if not value['reason'].strip() or any(not part.strip() for part in value.get('path', [])):
        raise ValueError('缺少依据')
    return value


def verify(row, rid, event, code, expected, receipt):
    for key, value in {**event, **expected, 'tenant_id': 'demo', 'run_id': rid}.items():
        if key not in row or snapshot_digest(row[key]) != snapshot_digest(value):
            raise ValueError('独立回读不符')
    if (receipt.get('node') != code or receipt.get('unit') != code
            or snapshot_digest(receipt.get('after')) != snapshot_digest(expected)
            or set(receipt.get('columns', [])) != set(expected)
            or not any(snapshot_digest(x) == snapshot_digest(receipt) for x in row['changes'])):
        raise ValueError('回执不符')


def review_job(store, rid, decision, attempt):
    job = store.get_job(rid) or {}
    if (decision not in ('approve', 'reject') or job.get('status') != 'paused'
            or job.get('attempt') != attempt or job.get('component_id') != rid
            or job.get('component_type') != 'workflow' or job.get('user_id') != 'ops'
            or job.get('deployment_id') != 'corn-pilot' or job.get('session_id') != 'pilot-' + rid):
        raise HTTPException(409, '任务不在当前审核轮次')
    wf = Workflow(id=rid, name='corn-pilot', db=store, telemetry=False, steps=[])
    run = wf.get_run_output(rid, session_id=job['session_id'], user_id='ops')
    pending = run.step_requirements if run else None
    if not pending or len(pending) != 1 or pending[0].step_name != 'human_confirm' or not pending[0].needs_output_review:
        raise HTTPException(409, '没有待处理的放行审核')
    req = pending[0]
    if decision == 'approve':
        req.confirm()
    else:
        req.reject()
    result = store.continue_job(rid, {'step_requirements': [req.to_dict()]})
    if result['outcome'] != 'queued':
        raise HTTPException(409, '审核状态已变更，请刷新')
    return {'run_id': rid, 'status': 'queued'}


def full_workflow(store, rid, snap, client, limit, **options):
    from judgment_agent.workflows.rules import RuleContext

    def approved(ctx):
        job = store.get_job(ctx.run_id) or {}
        reqs = (job.get('payload') or {}).get('continue', {}).get('step_requirements', [])
        return (len(reqs) == 1 and reqs[0].get('step_name') == 'human_confirm'
                and reqs[0].get('confirmed') is True)

    frozen = snap['definition']
    event = snap['event']
    ctx = RuleContext(rid, 'demo', event['event_id'], 'dry-run', 'zh',
                      {'reports': snap['reports'], 'business_version': event['version']},
                      {'start': {'event': event}}, client)
    wf = assemble_agents(frozen, snapshot_digest(frozen), KEY, user_id='ops', run_id=rid,
                         rule_context=ctx, approval=approved, receipt_lookup=client.lookup_receipt,
                         analysis_limit=limit, **options)
    return Workflow(id=rid, name='corn-pilot', db=store, telemetry=False, steps=wf.steps)


def pilot():
    load_env_file()
    cfg = load_config()
    if not cfg.features.allow_real_model:
        raise RuntimeError('需要显式开启真实模型')
    db = create_db(cfg)
    if db.engine.url.database == 'judgment':
        raise RuntimeError('旧版队列已停用，请使用 public 联调入口')
    base = require_env(cfg.business.base_url_env).rstrip('/')
    if base != 'http://127.0.0.1:18090':
        raise ValueError('仅允许本机模拟业务服务')
    headers = {'Authorization': 'Bearer ' + require_env(cfg.business.token_env)}
    store = PostgresDb(db_engine=db.engine, db_schema='phase2_native', job_table='pilot_jobs')
    queue = QueueConfig(durable=True, max_concurrency=2, max_attempts=1, timeout_seconds=300,
                        poll_interval=0.8, deployment_id='corn-pilot')

    def business(path, body=None):
        response = httpx.request('POST' if body is not None else 'GET', base + path, json=body,
                                 headers=headers, trust_env=False, timeout=cfg.business.timeout_seconds)
        response.raise_for_status()
        return response.json()

    def query(rid):
        return select(flow_run).filter_by(run_id=rid, tenant_id='demo', user_id='ops', mode=MODE,
                                          flow_code=KEY['flow_code'], flow_version=3)

    def record(rid, status, **entry):
        with db.session_factory.begin() as session:
            row = session.execute(query(rid).with_for_update()).mappings().one()
            state = dict(row.state)
            state['trace'] = [*state['trace'], entry]
            session.execute(flow_run.update().where(flow_run.c.run_id == rid).values(state=state, status=status))

    from judgment_agent.tools.business_http import BusinessHttpClient

    client = BusinessHttpClient(base, require_env(cfg.business.token_env), cfg.business.timeout_seconds)
    limit = asyncio.Semaphore(4)

    def resolve(component_type, component_id, **kwargs):
        rid = component_id
        if component_type != 'workflow' or not re.fullmatch('run-[a-f0-9]{12}', rid):
            raise ValueError('非试点作业')
        with db.session_factory.begin() as session:
            row = session.execute(query(rid)).mappings().one()
            snap = row.snapshot
            if snapshot_digest(snap) != row.snapshot_sha256:
                raise ValueError('快照不符')
            frozen = snap['definition']
            if freeze_agents(session, KEY, preview=True, prefix=None if snap.get('full') else 2) != frozen:
                raise ValueError('试点配置或授权已变更')
        event = snap['event']
        reads = []
        if snap.get('full'):
            if any(s['model']['model_id'] != 'qwen3.6-plus' for s in frozen['agents'].values()):
                raise ValueError('完整试点仅支持千问 3.6 Plus')
            return full_workflow(store, rid, snap, client, limit, config=cfg, grants=frozenset(),
                                 allowed_skills={'judgment-demo', 'corn-analysis-demo'},
                                 allowed_tools={'calculator', 'graph-http', 'query_arrivals', 'indicator'},
                                 extra={'event_id': EVENT, 'http_get': business, 'http_reads': reads})
        wf = assemble_agents(frozen, snapshot_digest(frozen), KEY, config=cfg, user_id='ops', run_id=rid,
                             grants=frozenset(), allowed_skills={'judgment-demo'},
                             allowed_tools={'calculator','graph-http','query_arrivals'},
                             extra={'event_id': EVENT, 'http_get': business, 'http_reads': reads})
        parallel, judge = wf.steps
        for step in [*parallel.steps, judge]:
            code = step.name
            contract = frozen['contracts'][code]
            if (contract.get('allowed_fields') != [FIELDS[code]] or contract.get('target') != 'mock_business.judgment_wide'
                    or step.agent.model.id != 'qwen3.6-plus'):
                raise ValueError('模型或字段授权不符')
            agent = step.agent
            agent.output_schema = None
            schema = json.dumps(SCHEMAS[code].model_json_schema(), ensure_ascii=False)
            agent.instructions = agent.instructions + '\n只返回符合以下 Schema 的 JSON 对象，不能使用代码围栏。' + schema
            if code == 'classify':
                agent.instructions += '\n必须调用 query_arrivals，event_id 为 EVT-CORN-001。'
            if code == 'initial_judge':
                agent.instructions += '\n在 reason 中说明走势方向和依据，注明模拟数据。'

        def save(code, value):
            path = '/demo/preview/' + rid
            expected = event if code == 'start' else {FIELDS[code]: value}
            receipt = business(path, {'node': code, 'unit': code, 'result': value})
            row = business(path)
            verify(row, rid, event, code, expected, receipt)
            record(rid, 'running', node=code, output=expected, receipt=receipt['seq'],
                   readback={k:row[k] for k in expected}, verified=True,
                   tools=list(reads) if code == 'classify' else [])

        def begin(step_input):
            save('start', {'event': event})
            return StepOutput(content=event)

        def merge(step_input):
            values = {k: checked(k, step_input.get_step_output(k).content) for k in ('classify','graph_path')}
            if not any(x['tool'] == 'query_arrivals' for x in reads):
                raise ValueError('缺少真实到港量查询')
            for code, value in values.items():
                save(code, value)
            return StepOutput(content={'event':event, **values})

        def finish(step_input):
            value = checked('initial_judge', step_input.get_step_output('initial_judge').content)
            save('initial_judge', value)
            record(rid, 'verified', node='verified')
            return StepOutput(content=value)

        def action(name, func):
            return Step(name=name, step_id=name, executor=func, max_retries=0)

        record(rid, 'running', node='worker')
        return Workflow(id=rid, name='corn-pilot', db=store, telemetry=False, steps=[
            action('start', begin), parallel, action('verify_parallel', merge), judge, action('verify_trend', finish)])

    worker = QueueWorker(resolve_queue_store(queue, store), resolve, queue)

    @asynccontextmanager
    async def lifespan(app):
        await worker.start()
        try:
            yield
        finally:
            await worker.stop()
            client.close()
            db.engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])

    @app.middleware('http')
    async def local(request: Request, call_next):
        if (request.client.host != '127.0.0.1' or request.headers.get('origin') not in (None, 'http://' + request.headers['host'])
                or (request.url.path.startswith('/runs') and request.headers.get('x-pilot') != 'v3')):
            return JSONResponse({'detail':'仅限本机同源访问'}, status_code=403)
        try:
            response = await call_next(request)
        except (ValueError, RuntimeError, httpx.HTTPError) as exc:
            return JSONResponse({'detail':type(exc).__name__}, status_code=503)
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/')
    def page():
        return FileResponse(Path(__file__).parents[1] / 'web' / 'pilot.html')

    @app.post('/runs/{rid}/review')
    async def decide(rid: str, decision: str, attempt: int):
        def accept():
            with db.session_factory() as session:
                row = session.execute(query(rid)).mappings().first()
                if not row or not row.snapshot.get('full') or snapshot_digest(row.snapshot) != row.snapshot_sha256:
                    raise HTTPException(409, '无有效的完整流程快照')
            return review_job(store, rid, decision, attempt)

        result = await asyncio.to_thread(accept)
        worker.wake()
        return result

    def submit(request_id, full):
        rid = 'run-' + snapshot_digest(str(request_id))[:12]
        with db.session_factory.begin() as session:
            session.connection().exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            prior = session.execute(query(rid)).mappings().first()
            if not prior:
                event = business('/demo/events/' + EVENT)
                if set(event) != EVENT_KEYS or event['event_id'] != EVENT or event['source'] != '模拟资讯':
                    raise ValueError('非样例事件')
                frozen = freeze_agents(session, KEY, preview=True, prefix=None if full else 2)
                snap = {'definition':frozen, 'event':event, 'request_id':str(request_id)}
                if full:
                    pins = frozen['contracts']['analyst_units']['candidate_versions']
                    if set(pins) != {'market_analyst', 'data_analyst'} or len(frozen['contracts']) != 27:
                        raise HTTPException(409, '完整试点配置不符')
                    if any(c['code'] == 'data-search-mcp' for s in frozen['agents'].values() for c in s['capabilities']):
                        raise HTTPException(403, '完整流程需要独立 MCP 授权，当前试点未配置')
                    snap.update(full=True, reports=[{'agent': role, 'analyst_id': role} for role in sorted(pins)])
                session.execute(insert(flow_run).values(run_id=rid, tenant_id='demo', user_id='ops', mode=MODE,
                    event_id=EVENT, flow_code=KEY['flow_code'], flow_version=3, snapshot=snap,
                    snapshot_sha256=snapshot_digest(snap), status='pending',state={'trace':[]}))
            else:
                if prior.snapshot['request_id'] != str(request_id) or prior.snapshot.get('full', False) != full:
                    raise HTTPException(409)
                if prior.status != 'pending':
                    return rid
                event = prior.snapshot['event']
        if not store.get_job(rid):
            job = QueuedJob(id=rid, component_type='workflow', component_id=rid, session_id='pilot-'+rid,
                            user_id='ops', deployment_id='corn-pilot', idempotency_key=rid,
                            payload={'input':json.dumps(event, ensure_ascii=False),'kwargs':{}})
            result = store.enqueue_job(job.to_dict(), max_depth=20)
            if not result.get('accepted') and not store.get_job(rid):
                raise HTTPException(503, '队列未受理')
        return rid

    @app.post('/runs/{request_id}')
    async def start(request_id: UUID, full: bool = False):
        rid = await asyncio.to_thread(submit, request_id, full)
        worker.wake()
        return {'run_id':rid}

    @app.get('/runs')
    def recent():
        with db.session_factory() as session:
            stmt = select(flow_run.c.run_id, flow_run.c.created_at).filter_by(
                tenant_id='demo', user_id='ops', mode=MODE, flow_code=KEY['flow_code'], flow_version=3)
            return [dict(x) for x in session.execute(stmt.order_by(flow_run.c.created_at.desc()).limit(30)).mappings()]

    @app.get('/runs/{rid}')
    def detail(rid: str):
        with db.session_factory() as session:
            row = session.execute(query(rid)).mappings().first()
            if not row:
                raise HTTPException(404)
        job = store.get_job(rid) or {}
        status = job.get('status','pending')
        if status == 'completed' and not row.snapshot.get('full') and row.status != 'verified':
            status = 'failed'
        from agno.db.base import SessionType

        from judgment_agent.runtime.native_view import run_view, safe

        if snapshot_digest(row.snapshot) != row.snapshot_sha256:
            raise HTTPException(409, '快照校验失败')
        session_data = store.get_session('pilot-' + rid, session_type=SessionType.WORKFLOW,
                                         user_id='ops', deserialize=False) or {}
        native = next((r for r in session_data.get('runs') or [] if r.get('run_id') == rid), {})
        frozen = row.snapshot['definition']
        wide = None
        if re.fullmatch(r'run-[a-f0-9]{12}', rid) and row.status == 'verified':
            try:
                saved = business('/demo/preview/' + rid)
                if (saved.get('run_id') == rid and saved.get('tenant_id') == 'demo'
                        and saved.get('event_id') == row.snapshot['event']['event_id']):
                    wide = safe(saved)
            except (httpx.HTTPError, ValueError):
                pass  # Historical execution data remains available during a business outage.
        return {'run_id': rid, 'status': status, 'attempt': job.get('attempt'), 'input': safe(row.snapshot['event']),
                'full': row.snapshot.get('full', False), 'wide': wide,
                'review': safe(native.get('step_requirements') or []),
                'error': safe(job.get('error')) if status == 'failed' else None,
                'trace': safe(row.state['trace']), 'agents': {k: describe_mounts(v) for k, v in frozen['agents'].items()},
                **run_view(frozen, native)}

    return app
