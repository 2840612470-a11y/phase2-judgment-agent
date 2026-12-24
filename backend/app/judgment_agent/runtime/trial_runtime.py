"""Explicit, local, draft-only analyst preview. No formal writeback or publication."""
import asyncio
import json
import re
from contextlib import asynccontextmanager
from time import monotonic
from uuid import UUID

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.db.schemas.jobs import QueuedJob
from agno.os.job_queue import QueueConfig, QueueWorker, resolve_queue_store
from agno.workflow import HumanReview, Step, StepOutput, Workflow
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import create_engine

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.models.credentials import MODEL, lookup, model_pin, runtime_model
from judgment_agent.runtime.native_view import safe
from judgment_agent.workflows.analyst_execution import collect_reports, execute_plan

DEPLOY = 'demo-v14-analyst'
STAGES = {'split_topics', 'report', 'analysis'}


def questions(raw, limit):
    values = raw.get('topics') if isinstance(raw, dict) else None
    if not isinstance(values, list) or not 1 <= len(values) <= min(limit, 3):
        raise ValueError('拆题数量不符')
    if not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError('题目不能为空')
    clean = [v.strip() for v in values]
    if len(set(clean)) != len(clean):
        raise ValueError('重复题目')
    return {f'Q{i}': v for i, v in enumerate(clean, 1)}


def arrival_path(cfg):
    allowed = {'method': 'GET', 'path': '/demo/arrivals/{event_id}', 'binding': 'event_id',
               'parameter': 'event_id', 'service': 'business'}
    if any(cfg.get(k) != v for k, v in allowed.items()):
        raise ValueError('取数契约不在授权范围')
    return cfg['path'].format(event_id='EVT-CORN-001')


def freeze(connect, full=False, *, current=None):
    from contextlib import nullcontext
    with (connect() if current is None else nullcontext(current)) as c:
        if current is None:
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        pin = model_pin(lookup(c))
        data = c.execute("""SELECT event,snapshot FROM public.judgment_wide WHERE tenant_id='demo'
          AND event_id='EVT-CORN-001' AND business_version='v1'""").fetchone()
        prompts = c.execute("""SELECT n.config#>>'{binding,stage}' AS stage,p.id,v.version,
          v.config->>'instructions' AS instructions FROM public.orchestration_node n
          JOIN public.capability p ON p.tenant_id=n.tenant_id AND p.module=n.config#>>'{binding,module}'
          AND p.resource_type=n.config#>>'{binding,stage}' AND p.kind='PROMPT'
          JOIN public.capability_version v ON v.tenant_id=p.tenant_id AND v.capability_id=p.id
          WHERE n.tenant_id='demo' AND n.flow_code='corn-judgment' AND n.version=4
          AND (%s OR n.node_code IN ('split_topics','report','analyst_units')) AND v.status='DRAFT'
          AND v.version=(SELECT max(version) FROM public.capability_version WHERE tenant_id=p.tenant_id
           AND capability_id=p.id AND status='DRAFT')""", (full,)).fetchall()
        nodes = c.execute("""SELECT node_code,node_name,node_type,parent_code,slot,position,config,contract
            FROM public.orchestration_node WHERE tenant_id='demo' AND flow_code='corn-judgment'
            AND version=4 ORDER BY node_code""").fetchall() if full else []
        resource = c.execute("""SELECT v.config,v.version FROM public.capability p
          JOIN public.capability_version v ON p.tenant_id=v.tenant_id AND p.id=v.capability_id
          WHERE p.tenant_id='demo' AND p.id='query_arrivals' AND p.enabled AND p.kind='PLUGIN'
          AND v.version=1 AND v.status IN ('DRAFT','PUBLISHED')""").fetchone()
        people = c.execute("""SELECT a.id,a.name,v.version,v.persona,v.work_method,v.model_ref,v.resources
          FROM public.agent a JOIN public.agent_version v ON a.tenant_id=v.tenant_id AND a.id=v.agent_id
          WHERE a.tenant_id='demo' AND a.agent_type='ANALYST' AND a.category_id='玉米' AND a.enabled AND v.status='DRAFT'
          AND v.model_ref=%s ORDER BY a.id""", (MODEL,)).fetchall()
    from judgment_agent.workflows.judgment_workflow import FORMATS
    expected = STAGES.union(FORMATS) if full else STAGES
    if full and (len(nodes) != 25 or not resource or len(people) != 4):
        raise ValueError('完整联调缺少节点、取数插件或分析师')
    if not data or len(prompts) != len(expected) or {p['stage'] for p in prompts} != expected:
        raise ValueError('缺少事件或提示词版本有歧义')
    if not people or len({p['id'] for p in people}) != len(people):
        raise ValueError('请先绑定并启用联调分析师草稿')
    if resource:
        arrival_path(resource['config'])
    return {**data, 'nodes': nodes, 'arrivals': resource, 'model': pin, 'people': {p['id']: p for p in people},
            'prompts': {p['stage']: p for p in prompts}}


def build(rid, snap, store, connect, live, limit, fetch=None, client=None):
    from judgment_agent.workflows.judgment_workflow import FORMATS, assemble
    full = bool(snap.get('nodes'))
    base = {'event': snap['event'], 'snapshot': snap['snapshot']}
    people = snap['people']
    outputs = {}
    ref = {'id': 'query_arrivals', 'version': 1}
    plugins = {k: bool(fetch and snap.get('arrivals') and ref in v.get('resources', []))
               for k, v in people.items()}

    async def invoke(stage, role, payload):
        ident = payload.get('unit_key', role or stage)
        label = f'{stage}/{ident}'
        prompt = snap['prompts'][stage]
        actor = people.get(role, {})
        fmt = {**FORMATS, 'split_topics': '输出 {"topics":["问题文本"]}，最多三题。',
               'report': '输出 {"claims":[{"topic":"Q1","data":[]}],"reason":"理由"}。不参与时 claims 为空，理由不少于20字。',
               'analysis': '输出 {"status":"已输出或无贡献","summary":"结论","references":["event"]}。仅引用 event 或 snapshot。无贡献理由至少20字。'}[stage]
        instructions = '\n'.join([actor.get('persona') or '', actor.get('work_method') or '',
                                  prompt['instructions'], '仅使用输入中的模拟材料。没有返回值不得声称已取数。仅输出 JSON。', fmt])
        if stage == 'report':
            instructions += (' 需要到港量时在 data 填 ["C51"]。' if plugins[role] else ' 没有取数插件，需取数的题将未安排。')
        evidence = {'stage': stage, 'role': role, 'input': {**base, **payload}, 'prompt': prompt,
                    'model': snap['model'], 'status': 'running'}
        live[label] = evidence
        start = monotonic()
        try:
            if stage == 'analysis' and payload.get('data'):
                if payload['data'] != ['C51'] or not plugins[role]:
                    raise ValueError('未授权的数据项')
                if await asyncio.to_thread(freeze, connect, full) != snap:
                    raise ValueError('取数授权已变化')
                path = arrival_path(snap['arrivals']['config'])
                record = await fetch(path)
                if (record.get('event_id') != 'EVT-CORN-001' or record.get('source') != 'SYNTHETIC'
                        or type(record.get('tonnes')) is not int or type(record.get('change_pct')) is not int):
                    raise ValueError('到港量返回不合法')
                evidence['tools'] = [{'name': 'query_arrivals', 'method': 'GET', 'path': path, 'result': record}]
                evidence['input']['C51'] = record
                instructions += ' 本题已提供 C51 模拟到港量，单位是吨，不是价格。'
            if stage == 'analysis':
                allowed = ['event', 'snapshot'] + (['C51'] if 'C51' in evidence['input'] else [])
                instructions += (' 严格返回恰好三个字段。status 二选一：已输出、无贡献。summary 为字符串。'
                                 'references 为字符串数组，元素只能逐字使用以下编号，禁止对象、说明或路径：'
                                 + json.dumps(allowed) + '。示例：{"status":"已输出","summary":"结论","references":["event"]}。')
            async with limit:
                model = await asyncio.to_thread(runtime_model, connect, snap['model'])
                agent = Agent(model=model, instructions=instructions, telemetry=False, retries=0)
                run = await agent.arun(json.dumps(evidence['input'], ensure_ascii=False), stream=False)
                if run.status.value.lower() != 'completed':
                    raise ValueError('模型未完成')
                result = json.loads(run.content)
                refs = {'event', 'snapshot'} | ({'C51'} if 'C51' in evidence['input'] else set())
                if stage == 'analysis' and not set(result['references']) <= refs:
                    raise ValueError('引用不合法')
                evidence.update(status='returned', output=result)
                return result
        except asyncio.CancelledError:
            evidence.update(status='cancelled')
            raise
        except (ValueError, RuntimeError, TypeError, KeyError, OSError) as exc:
            evidence.update(status='failed', error=type(exc).__name__)
            raise ValueError('模型调用或输出格式失败') from None
        finally:
            evidence['duration_ms'] = round((monotonic() - start) * 1000)

    async def split(step_input):
        outputs['topics'] = questions(await invoke('split_topics', '', {}), base['snapshot']['split_limit'])
        return StepOutput(content=outputs['topics'])

    async def report(step_input):
        collected = await collect_reports(plugins, outputs['topics'], base['snapshot']['indicators'], invoke)
        outputs['report'] = collected
        live['plan'] = {'status': 'frozen', **collected}
        return StepOutput(content=safe(collected))

    async def analyze(step_input):
        result = await execute_plan(outputs['topics'], invoke, **outputs['report'])
        return StepOutput(content={'topics': outputs['topics'], **result, 'evidence': live, 'published': False})

    if full:
        async def get_arrivals():
            path = arrival_path(snap['arrivals']['config'])
            record = await fetch(path)
            if record.get('event_id') != base['event']['event_id'] or record.get('source') != 'SYNTHETIC':
                raise ValueError('模拟数据不匹配')
            live['query_arrivals'] = {'status': 'completed', 'path': path, 'result': record}
            return record
        return assemble(rid, snap, store, live, invoke, plugins, client, questions, get_arrivals)

    return Workflow(id=rid, name=DEPLOY, telemetry=False, db=store, steps=[
        Step(name=name, executor=fn, max_retries=0, human_review=HumanReview(on_error='fail'))
        for name, fn in [('split_topics', split), ('report', report), ('analyst_units', analyze)]])


def replay(job, recorded, live):
    steps = {x['step_name']: x['content'] for x in recorded or []
             if x.get('step_name') in ('split_topics', 'report') and isinstance(x.get('content'), dict)}
    error = None
    if job['status'] == 'failed':
        error = '专项执行失败，请检查已记录的步骤'
        if job.get('error') == '无可执行认领，禁止汇合':
            error = job['error']
            plan = steps.get('report', {}).get('plan') or live.get('plan', {}).get('plan')
            if plan and not plan['units']:
                error = ('认领均因未授权取数插件而未安排，请检查挂载范围' if plan['skipped']
                         else '无人认领，请查看各分析师报到理由')
    return {'steps': {**steps, **live}, 'error': error}


def routes(connect, url, token):
    import os
    pilot_url = 'http://127.0.0.1:18794' if os.getenv('JUDGMENT_EVENT_PILOT') == '1' else 'http://127.0.0.1:18793'
    from judgment_agent.tools.business_http import BusinessHttpClient
    event_only = os.getenv('JUDGMENT_EVENT_PILOT') == '1'
    deployment = 'demo-event-library' if event_only else DEPLOY
    client = BusinessHttpClient(pilot_url, token, pilot=True)
    router = APIRouter()
    traces = {}
    limit = asyncio.Semaphore(4)
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    store = PostgresDb(db_engine=engine, db_schema='public', job_table='agno_jobs')
    queue = QueueConfig(durable=True, max_concurrency=4, max_attempts=1, timeout_seconds=600,
                        poll_interval=1, deployment_id=deployment)

    def get(rid):
        if not re.fullmatch('(?:trial|event)-[a-f0-9]{32}', rid):
            raise HTTPException(404)
        job = store.get_job(rid, strict=True)
        if job and (job['deployment_id'] != deployment or job['user_id'] != 'ops' or job['session_id'] != rid):
            raise HTTPException(404)
        return job

    async def fetch(path):
        import httpx

        async with httpx.AsyncClient(base_url='http://127.0.0.1:18793', trust_env=False, timeout=5) as client:
            res = await client.get(path, headers={'X-Pilot': 'v3'})
            return res.raise_for_status().json()

    def resolve(component_type, component_id, **kwargs):
        job = get(component_id)
        if component_type != 'workflow' or not job:
            raise ValueError('作业不匹配')
        snap = job['payload']['frozen']
        if snap.get('mode') == 'event_library':
            from judgment_agent.runtime.event_trials import resolve_event
            return resolve_event(component_id, snap, store, client, connect, limit)
        if snapshot_digest(snap) != snapshot_digest(freeze(connect, bool(snap.get('nodes')))):
            raise ValueError('联调配置已经变更')
        if len(traces) >= 64:
            old = next((k for k in traces if get(k)['status'] in ('completed','failed','cancelled')), None)
            if old:
                traces.pop(old, None)
        traces[component_id] = {}
        from judgment_agent.workflows.judgment_workflow import DebugForms
        sink = DebugForms(component_id, snap) if job['payload'].get('debug') else client
        return build(component_id, snap, store, connect, traces[component_id], limit, fetch, sink)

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

    from judgment_agent.runtime.event_trials import event_routes
    router.include_router(event_routes(client, connect, store, worker, get, deployment))
    if event_only:
        return router, lifespan

    @router.post('/trials/{request_id}')
    async def submit(request_id: UUID, request: Request):
        if request.headers.get('origin') != 'http://' + request.headers['host']:
            raise HTTPException(403)
        rid = 'trial-' + request_id.hex
        if not await asyncio.to_thread(get, rid):
            try:
                debug = request.headers.get('x-debug') == 'full'
                write = request.headers.get('x-demo-write') == 'EVT-CORN-001:v1'
                if debug and write:
                    raise HTTPException(409, '调试模式不允许业务写入')
                snap = await asyncio.to_thread(freeze, connect, debug or write)
                if write:
                    with connect() as c:
                        if c.execute("""SELECT 1 FROM public.judgment_wide WHERE tenant_id='demo'
                            AND event_id='EVT-CORN-001' AND business_version='v1' AND task_id IS NOT NULL""").fetchone():
                            raise HTTPException(409, '该业务版本已有任务，禁止重新推理')
                if debug or write:
                    build(rid, snap, store, connect, {}, limit, fetch, None if debug else client)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from None
            job = QueuedJob(id=rid, component_type='workflow', component_id=rid, user_id='ops', session_id=rid,
                            deployment_id=deployment, idempotency_key=rid,
                            payload={'input': 'EVT-CORN-001', 'kwargs': {}, 'frozen': snap, 'debug': debug})
            result = await asyncio.to_thread(store.enqueue_job, job.to_dict(), max_depth=20)
            if not result.get('accepted') and not await asyncio.to_thread(get, rid):
                raise HTTPException(503, '未入队')
            worker.wake()
        return {'id': rid}

    @router.get('/trials/{rid}')
    async def detail(rid: str):
        if not rid.startswith('trial-'):
            raise HTTPException(404)
        job = await asyncio.to_thread(get, rid)
        if not job:
            raise HTTPException(404)
        row = None
        if job['status'] in ('completed', 'failed', 'cancelled'):
            with connect() as c:
                row = c.execute("""SELECT run_data->'content' AS result,run_data->'step_results' AS recorded
                 FROM public.agno_runs WHERE run_id=%s AND session_id=%s AND user_id='ops'""", (rid, rid)).fetchone()
        result = row['result'] if row and job['status'] == 'completed' else None
        view = replay(job, row['recorded'] if row else [], traces.get(rid, {}))
        from judgment_agent.core.public_config import ordered
        snap = job['payload']['frozen']
        nodes = ordered(snap['nodes']) if snap.get('nodes') else []

        def flatten(items):
            for item in items or []:
                if item.get('step_name'):
                    status = 'failed' if item.get('success') is False else '已记录'
                    yield item['step_name'], {'output': item.get('content'), 'status': status}
                yield from flatten(item.get('steps'))

        if row and nodes:
            view['steps'] = {**dict(flatten(row['recorded'])), **traces.get(rid, {})}
        timing = {label: job.get(key) for key, label in (
            ('created_at', '创建时间（Unix 秒）'), ('locked_at', '锁定时间（Unix 秒）'),
            ('completed_at', '结束时间（Unix 秒）'), ('attempt', '尝试计数'), ('max_attempts', '尝试上限'))}
        return safe({'status': job['status'], 'id': rid, 'queue': timing, **view, 'result': result, 'nodes': nodes,
                     'people': list(snap['people'].values()), 'model': snap['model'],
                     'prompts': snap['prompts'], 'event': snap['event'], 'debug': job['payload'].get('debug', False)})

    return router, lifespan
