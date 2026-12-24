"""Local read-only access to the pre-cutover pilot. No worker or schema bootstrap."""
import re
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url
from starlette.middleware.trustedhost import TrustedHostMiddleware

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.native_view import run_view, safe

app = FastAPI(openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
ROOT = Path(__file__).resolve()
SOURCE = """
 FROM public.agno_jobs j JOIN public.agno_runs r ON r.run_id=j.id AND r.session_id=j.session_id
 JOIN public.agno_sessions s ON s.session_id=r.session_id
 CROSS JOIN LATERAL (SELECT s.session_data->'pilot_history' AS doc) h
 JOIN public.judgment_wide w ON w.tenant_id=h.doc->>'tenant_id' AND w.history ? j.id
 AND w.event_id=h.doc#>>'{snapshot,event,event_id}' AND w.business_version=h.doc#>>'{snapshot,event,version}'
 WHERE w.tenant_id='demo' AND j.user_id='ops' AND r.user_id='ops' AND s.user_id='ops'
 AND w.event_id='EVT-CORN-001' AND j.status='completed' AND h.doc->>'run_id'=j.id
"""


def db_url():
    url = make_url(dotenv_values(ROOT.parents[3] / '.env.91', interpolate=False)['JUDGMENT_DATABASE_DSN'])
    if (url.host, url.port, url.database, url.username) != ('10.88.24.91', 5432, 'judgment', 'deerflow'):
        raise HTTPException(503, '开发库目标不符')
    if url.query:
        raise ValueError('禁止额外连接参数')
    return url


def connect(write=False):
    url = db_url()
    return psycopg.connect(**url.translate_connect_args(database='dbname', username='user'),
                           connect_timeout=5, row_factory=dict_row,
                           options='-c statement_timeout=8000 -c default_transaction_read_only=' + ('off' if write else 'on'))


def preview_app(routes, *, console=False, preview_scope=None, services=None):
    """业务路由由外部注入，仅综合联调入口挂载持久化 Worker。"""
    import secrets
    from contextlib import asynccontextmanager
    from judgment_agent.runtime.event_trials import preview_router
    from judgment_agent.tools.business_http import BusinessHttpClient
    token = secrets.token_urlsafe(32)
    port = 18796 if console else 18795
    client = BusinessHttpClient(f'http://127.0.0.1:{port}', token, pilot=True)
    client.preview_scope = preview_scope

    @asynccontextmanager
    async def lifespan(application):
        try:
            yield
        finally:
            client.close()

    application = FastAPI(openapi_url=None, lifespan=lifespan)
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
    application.middleware('http')(local)
    application.state.business_client = client
    for route in routes(connect if console else None, token).routes:
        if route.path in ('/demo/internal/module-rules/batch-resolve', '/demo/events/{event_id}/versions/{version}'):
            application.router.routes.append(route)
    application.include_router(preview_router(client))
    if console:
        from judgment_agent.runtime.business_console import console_routes
        from judgment_agent.runtime.event_queue import live_routes
        for route in routes(connect, token).routes:
            if route.path == '/demo/event-library/query/{kind}':
                application.router.routes.append(route)
        from judgment_agent.runtime.flow_console import flow_routes
        edit_key = secrets.token_hex(24)
        application.state.console_key = edit_key
        application.include_router(flow_routes(connect, client, edit_key, services=services))
        application.include_router(console_routes(client))
        live, lifecycle = live_routes(client, connect, db_url(), services=services)
        application.include_router(live)
        application.router.lifespan_context = lifecycle

    @application.get('/')
    def preview_home():
        html = page().body.decode('utf-8')
        flags = 'data-preview="yes"'
        if console:
            flags += f' data-console="{edit_key}"'
            if callable(getattr(client,'debug_offer',None)):
                flags += ' data-local-debug="yes"'
            script = (ROOT.parents[1] / 'web' / 'console.js').read_text(encoding='utf-8')
            html = html.replace('// CONSOLE_ENTRY', script)
        return HTMLResponse(html.replace('data-api="/api"', 'data-api="/api" ' + flags, 1))
    return application


def trial_app(business_routes):
    import secrets

    from judgment_agent.runtime.trial_runtime import routes

    token = secrets.token_urlsafe(32)
    app.include_router(business_routes(connect, token))
    router, lifespan = routes(connect, db_url(), token)
    app.include_router(router, prefix='/api')
    app.include_router(router, prefix='/v14', include_in_schema=False)  # 兼容旧联调客户端
    app.router.lifespan_context = lifespan
    return app


@app.get('/api/preview')
@app.get('/v14/preview', include_in_schema=False)
def preview_config():
    from judgment_agent.core.public_config import preview

    with connect() as c:
        try:
            from judgment_agent.runtime.trial_runtime import freeze
            from judgment_agent.workflows.native_rules import REFS
            data = preview(c)
            data['native_refs'] = {kind: sorted(names) for kind, names in REFS.items()}
            try:
                from judgment_agent.workflows.judgment_workflow import assemble
                snap = freeze(connect, full=True, current=c)
                projection = {}
                assemble('preview', snap, None, {}, None, {}, None, None, None, projection=projection)
                data.update(model=snap['model'], prompts=snap['prompts'], people=list(snap['people'].values()),
                            assembly=projection, arrivals=snap['arrivals'])
            except ValueError as exc:
                data['warning'] = str(exc)
            return safe(data)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None


@app.get('/demo/arrivals/EVT-CORN-001')
def arrivals():
    return {'event_id': 'EVT-CORN-001', 'tonnes': 2380, 'change_pct': -12, 'source': 'SYNTHETIC'}


@app.get('/model')
def model():
    with connect() as c:
        return c.execute("""SELECT id,connection_status,last_test_at,enabled FROM public.model
          WHERE tenant_id='demo' AND id='qwen3.6-plus' AND credential_id='demo-maas-win'""").fetchone() or {'connection_status': 'MISSING'}


@app.post('/model/{action}')
async def configure(action: str, request: Request):
    from asyncio import to_thread

    from judgment_agent.models.credentials import install, probe

    if request.headers.get('origin') != 'http://' + request.headers['host']:
        raise HTTPException(403)
    if action == 'mount-arrivals':
        from judgment_agent.runtime.trial_runtime import arrival_path

        with connect(write=True) as c:
            tool = c.execute("""SELECT v.config FROM public.capability p JOIN public.capability_version v
              ON p.tenant_id=v.tenant_id AND p.id=v.capability_id WHERE p.tenant_id='demo'
              AND p.id='query_arrivals' AND p.kind='PLUGIN' AND v.version=1 AND v.status='DRAFT' FOR UPDATE""").fetchone()
            if not tool:
                raise HTTPException(409, '缺少指定的插件草稿')
            try:
                arrival_path(tool['config'])
            except ValueError:
                raise HTTPException(409, '取数协议不匹配') from None
            c.execute("UPDATE public.capability SET enabled=true WHERE tenant_id='demo' AND id='query_arrivals'")
            if c.execute("""UPDATE public.agent_version SET resources='[{"id":"query_arrivals","version":1}]'
              WHERE tenant_id='demo' AND status='DRAFT' AND resources='[]' AND version=2
              AND agent_id IN ('market_analyst','data_analyst')""").rowcount != 2:
                raise HTTPException(409, '资源已配置或草稿变化，未覆盖')
        return {'mounted': True}
    if action == 'enable-trial':
        with connect(write=True) as c:
            if c.execute("""UPDATE public.model SET enabled=true,revision=revision+1
              WHERE tenant_id='demo' AND id='qwen3.6-plus' AND credential_id='demo-maas-win'
              AND connection_status='PASS' AND NOT enabled""").rowcount != 1:
                raise HTTPException(409, '模型未通过连接测试或已启用')
            if c.execute("""UPDATE public.agent_version SET model_ref='qwen3.6-plus'
              WHERE tenant_id='demo' AND status='DRAFT' AND model_ref IS NULL AND
              (agent_id,version) IN (('market_analyst',2),('policy_analyst',1),('data_analyst',2),('technical_analyst',1))""").rowcount != 4:
                raise HTTPException(409, '分析师草稿已变更，未覆盖')
            if c.execute("""UPDATE public.agent SET enabled=true WHERE tenant_id='demo' AND agent_type='ANALYST' AND category_id='玉米'
              AND id IN ('market_analyst','policy_analyst','data_analyst','technical_analyst')""").rowcount != 4:
                raise HTTPException(409, '分析师清单不符')
        return {'status': 'enabled'}
    if action == 'test':
        try:
            return await to_thread(probe, connect)
        except ValueError:
            raise HTTPException(409, '当前用户无法解密') from None
    if action != 'save' or request.headers.get('content-type') != 'text/plain':
        raise HTTPException(400)
    try:
        key = (await request.body()).decode('ascii').strip()
        with connect(write=True) as c:
            install(c, key)
        return {'status': 'UNTESTED'}
    except ValueError:
        raise HTTPException(400, '请核对密钥格式') from None
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, '已存在，禁止覆盖') from None


@app.middleware('http')
async def local(request: Request, call_next):
    if (not request.client or request.client.host != '127.0.0.1'
            or request.headers.get('origin') not in (None, 'http://' + request.headers['host'])
            or (request.url.path != '/' and request.headers.get('x-pilot') != 'v3')):
        return JSONResponse({'detail': '仅本机同源访问'}, status_code=403)
    try:
        response = await call_next(request)
    except psycopg.Error:
        return JSONResponse({'detail': '历史库查询失败'}, status_code=503)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Frame-Options'] = 'DENY'
    return response


@app.get('/')
def page():
    html = (ROOT.parents[1] / 'web' / 'pilot.html').read_text(encoding='utf-8')
    return HTMLResponse(html.replace('<html lang="zh-CN"', '<html lang="zh-CN" data-api="/api"', 1))


@app.get('/runs')
def recent():
    with connect() as c:
        return c.execute("SELECT j.id AS run_id,j.created_at,j.status,'历史' AS kind" + SOURCE + """
            UNION ALL SELECT id,created_at,status,
              CASE WHEN payload->>'debug'='true' THEN '完整调试'
                   WHEN payload#>'{frozen,nodes}' IS NOT NULL THEN '完整' ELSE '专项' END
            FROM public.agno_jobs WHERE deployment_id='demo-v14-analyst' AND user_id='ops'
              AND session_id=id AND id ~ '^trial-[a-f0-9]{32}$'
              AND payload#>>'{frozen,event,tenant_id}'='demo'
            ORDER BY created_at DESC LIMIT 50""").fetchall()


@app.get('/runs/{rid}')
def detail(rid: str):
    if not re.fullmatch('run-[a-f0-9]{12}', rid):
        raise HTTPException(404)
    with connect() as c:
        row = c.execute('SELECT h.doc,j.status,j.attempt,r.run_data,w.history->j.id AS wide'
                        + SOURCE + ' AND j.id=%s', (rid,)).fetchone()
    if not row:
        raise HTTPException(404)
    doc = row['doc']
    snap = doc['snapshot']
    digest = doc.pop('digest', None)
    if snapshot_digest(doc) != digest or row['run_data'].get('run_id') != rid:
        raise HTTPException(409, '历史快照或运行编号不一致')
    return safe({'run_id': rid, 'status': row['status'], 'attempt': row['attempt'],
                 'input': snap['event'], 'wide': row['wide'], 'trace': doc['trace'],
                 **run_view(snap['definition'], row['run_data'])})
