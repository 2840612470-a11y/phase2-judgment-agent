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

from judgment_agent.runtime.event_live import DEPLOY, Ledger
from judgment_agent.runtime.bound_step import build_workflow
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.native_view import safe
from judgment_agent.workflows.event_parallel import LABELS


class Submission(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    version: int
    flow_code: str
    event_id: str
    business_version: str


def replay(job, state):
    if job['payload']['frozen']['digest'] != state['digest']:
        raise HTTPException(409, '作业与预算版本不符')
    steps = state['steps']
    from judgment_agent.workflows.event_contract import deliveries
    deliveries(steps)
    waiting = job['status'] in ('queued','pending','running','claimed','processing')
    calls = [a for group in state['calls'].values() for attempts in group.values() for a in attempts]
    snap = state['snapshot']
    if 'plans' in snap:
        if snapshot_digest(snap) != state['digest']:
            raise HTTPException(409, '执行快照不一致')
        controls, executed = [], []
        for node in snap['tree']:
            key = node['node_code']
            if key in steps:
                target = controls if node['node_type'] in ('Condition', 'Router') else executed
                item = dict(steps[key], 编号=key)
                if item.get('units'):
                    item['执行单元'] = [dict(unit, 记录=steps.get(unit['step'])) for unit in item['units']]
                target.append(item)
        writes = [k for k,p in snap['plans'].items() if p.get('write') and k in steps]
        verified = [k for k in writes if steps[k].get('status') == 'completed' and
                    steps[k].get('receipt',{}).get('verified') is True and
                    steps[k]['receipt'].get('digest') == snapshot_digest(steps[k].get('output'))]
        status = f'已核验写入 {len(verified)}/{len(writes)}' if writes else '无已核验业务写入'
        return safe(dict(id=job['id'], status=job['status'], 业务状态=status, 已核验写入节点=verified,
            模型次数=len(calls), 编排=snap['tree'], version=snap['flow_version'], 步骤=executed,
            控制节点=controls, 调用=dict(模型=state['calls'], 工具=state['tools']), HTTP=state['http']))
    failed = any(s['status'] == 'failed' for s in steps.values())
    result = steps.get('route', {}).get('output')
    outcome = '步骤失败，未放行' if failed else '未完成'
    if not failed and result and job['status'] == 'completed':
        outcome = '模拟去向：' + result
    return safe(dict(id=job['id'], status=job['status'], 业务状态=outcome, 正式写入=False,
        模型次数=len(calls), 规则=state['snapshot']['rules'], 编排=state['snapshot']['tree'],
        调用=dict(模型=state['calls'], 工具=state['tools']), HTTP=state['http'],
        version=state['snapshot'].get('flow_version', 2),
        控制节点=[steps[k] for k in ('relevance','release_route') if k in steps],
        步骤=[dict(steps.get(k, dict(name=v, status='跳过' if k == 'initial_judge' and 'release' in steps else '等待中' if waiting else '无记录')), 编号=k)
            for k,v in LABELS.items()]))


def live_routes(client, connect, url, *, services=None):
    router = APIRouter(prefix='/api/event-live')
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    store = PostgresDb(db_engine=engine, db_schema='public', job_table='agno_jobs')
    queue = QueueConfig(durable=True, max_concurrency=1, max_attempts=1, timeout_seconds=600,
                        poll_interval=3, deployment_id=DEPLOY)
    # QueueConfig limits this deployment to one active job.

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
        ledger = Ledger(connect, component_id)
        if services is None or 'plans' not in ledger.get()['snapshot']:
            raise ValueError('旧版仅供回放，未接入受信执行服务')
        return build_workflow(ledger, job['payload']['frozen']['digest'], connect, store, services)

    worker = QueueWorker(resolve_queue_store(queue, store), resolve, queue)

    @asynccontextmanager
    async def lifespan(app):
        if services is not None:
            await worker.start()
        try:
            yield
        finally:
            if services is not None:
                await worker.stop()
            client.close()
            engine.dispose()

    def submit(body):
        rid = 'event-' + body.request_id.hex
        ledger = Ledger(connect, rid)
        with connect(write=True) as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (rid,))
            existing = get(rid)
            request = body.model_dump(mode='json')
            if services is None:
                raise HTTPException(409, '未接入正式业务服务，未入队')
            if not all(x.strip() for x in (body.flow_code, body.event_id, body.business_version)):
                raise HTTPException(422, '流程编码、事件编号和业务版本不能为空')
            if existing:
                saved = ledger.get()
                if (saved['snapshot'].get('tenant_id') != services.tenant_id or
                        saved['snapshot'].get('request') != request or
                        snapshot_digest(saved['snapshot']) != existing['payload']['frozen']['digest']):
                    raise HTTPException(409, '该请求号已绑定其他输入')
                return dict(id=rid, status=existing['status'])
            tenant = services.tenant_id
            c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'{tenant}:flow:{body.flow_code}',))
            if c.execute('SELECT max(version) AS latest FROM public.orchestration WHERE tenant_id=%s AND flow_code=%s', (tenant, body.flow_code)).fetchone()['latest'] != body.version:
                raise HTTPException(409,'最新版本暂不支持真实执行，不会回退旧版')
            if not c.execute('SELECT 1 FROM public.agno_sessions WHERE session_id=%s', (ledger.sid,)).fetchone():
                if services is None or not body.event_id or not body.business_version:
                    raise HTTPException(409, '缺少正式服务或事件版本，旧执行器仅供回放')
                try:
                    from judgment_agent.runtime.workflow_admission import load_workflow
                    snapshot = load_workflow(c, request, services)
                    if not snapshot.get('plans') or not snapshot.get('tree'):
                        raise ValueError('缺少节点或冻结绑定')
                    ledger.create(snapshot)
                except ValueError as exc:
                    raise HTTPException(409, '执行树或资源不兼容，已停止受理') from exc
            state = ledger.get()
            snap = state['snapshot']
            if (snap.get('request') != request or snap.get('tenant_id') != tenant or
                    snap.get('flow_code') != body.flow_code or snap.get('flow_version') != body.version):
                raise HTTPException(409, '请求号已绑定其他版本')
            job = QueuedJob(id=rid, component_type='workflow', component_id=rid, session_id=rid,
                deployment_id=DEPLOY, user_id='ops', idempotency_key=rid,
                payload={'input':body.event_id,'kwargs':{},'frozen':{'digest':state['digest']}})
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

    timeline = """SELECT j.id,j.status,j.created_at,j.completed_at,r.created_at AS started_at
        FROM public.agno_jobs j LEFT JOIN public.agno_runs r
        ON r.run_id=j.id AND r.session_id=j.session_id AND r.user_id=j.user_id
        WHERE j.deployment_id=%s AND j.user_id='ops' AND j.session_id=j.id AND j.component_id=j.id"""

    @router.get('/runs')
    def recent(queue_only: bool=False):
        condition = " AND j.status IN ('running','queued','pending','claimed','processing')" if queue_only else ''
        with connect() as c:
            return c.execute(timeline + condition + ' ORDER BY j.created_at DESC,j.id DESC LIMIT 30', (DEPLOY,)).fetchall()

    legacy = {'demo-event-library':'事件库 · 旧串行', 'demo-v14-analyst':'完整研判 · 旧运行'}

    @router.get('/archive')
    def archive():
        with connect() as c:
            rows = c.execute(timeline.replace('SELECT j.id', 'SELECT j.deployment_id,j.id').replace('j.deployment_id=%s','j.deployment_id=ANY(%s)') + ' ORDER BY j.created_at DESC LIMIT 30', (list(legacy),)).fetchall()
        return [dict(row, 来源=legacy[row['deployment_id']]) for row in rows]

    @router.get('/archive/{rid}')
    def old_detail(rid:str):
        if not re.fullmatch('(?:trial|event)-[a-f0-9]{32}', rid):
            raise HTTPException(404)
        with connect() as c:
            row = c.execute(timeline.replace('SELECT j.id', "SELECT j.deployment_id,r.run_data->'step_results' AS records,j.id").replace('j.deployment_id=%s','j.deployment_id=ANY(%s)') + ' AND j.id=%s AND r.run_data->>\'run_id\'=j.id', (list(legacy),rid)).fetchone()
        if not row: raise HTTPException(404)
        nodes, steps = [], []
        def visit(items, parent=None):
            for pos, item in enumerate(items or [], 1):
                key = 'old_' + str(len(nodes))
                content = item.get('content')
                data = content if isinstance(content, dict) and row['deployment_id']=='demo-event-library' else {}
                code = item.get('step_name') or key
                nodes.append(dict(node_code=key,node_name=data.get('name') or LABELS.get(code,code),parent_code=parent,position=pos,slot='steps',node_type=item.get('step_type'),config={}))
                steps.append(dict(节点=key,编号=code,status=data.get('status') or ('failed' if item.get('success') is False else '已记录'), **{k:data[k] for k in ('input','output','校验','duration_ms','复用来源') if k in data}))
                visit(item.get('steps'), key)
        visit(row.pop('records'))
        return safe(dict(**row,编排=nodes,步骤=steps,业务状态=legacy[row['deployment_id']]+' · 原生步骤回放'))

    @router.get('/metrics')
    def metrics(days:int=7):
        if days not in (1,7,30): raise HTTPException(422)
        with connect() as c:
            rows=c.execute("""SELECT j.id,j.status,j.created_at,s.session_data->'event_budget' AS budget
                FROM public.agno_jobs j LEFT JOIN public.agno_sessions s ON s.session_id='budget-'||j.id
                AND s.workflow_id=j.id AND s.user_id=j.user_id WHERE j.deployment_id=%s AND j.user_id='ops'
                AND j.session_id=j.id AND j.component_id=j.id AND j.created_at >= extract(epoch from now())-%s
                ORDER BY j.created_at DESC LIMIT 101""",(DEPLOY,days*86400)).fetchall()
        result=[]
        for row in rows[:100]:
            b=row.pop('budget') or {}
            steps=b.get('steps',{})
            result.append(dict(**row, 检查失败=[v['name'] for v in steps.values() if v.get('status')=='failed'],
                去向=steps.get('route',{}).get('output'), 有记录=bool(b),
                模型=[dict(阶段=k,动作=a,次数=len(v),状态=v[-1]['status']) for k,g in b.get('calls',{}).items() for a,v in g.items() if v],
                工具=[dict(阶段=k,动作=a,状态=v[-1]['status']) for k,g in b.get('tools',{}).items() for a,v in g.items() if v],
                接口=[{k:x.get(k) for k in ('method','path','duration_ms','status')} for x in b.get('http',[])]))
        return safe(dict(rows=result,truncated=len(rows)>100))

    @router.get('/runs/{key}')
    def detail(key: str):
        try:
            rid = key if key.startswith('event-') else 'event-' + UUID(key).hex
        except ValueError:
            raise HTTPException(404) from None
        job = get(rid)
        if not job:
            raise HTTPException(404)
        with connect() as c:
            times = c.execute(timeline + ' AND j.id=%s', (DEPLOY,rid)).fetchone()
        if not times: raise HTTPException(404)
        return {**replay(job, Ledger(connect, rid).get()), **times}

    return router, lifespan
