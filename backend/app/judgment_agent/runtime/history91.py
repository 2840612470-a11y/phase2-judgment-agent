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


def connect(write=False):
    url = make_url(dotenv_values(ROOT.parents[3] / '.env.91', interpolate=False)['JUDGMENT_DATABASE_DSN'])
    if (url.host, url.port, url.database, url.username) != ('10.88.24.91', 5432, 'judgment', 'deerflow'):
        raise HTTPException(503, '开发库目标不符')
    return psycopg.connect(**url.translate_connect_args(database='dbname', username='user'),
                           connect_timeout=5, row_factory=dict_row,
                           options='-c statement_timeout=8000 -c default_transaction_read_only=' + ('off' if write else 'on'))


@app.get('/v14/preview')
def preview_config():
    from judgment_agent.core.public_config import preview

    with connect() as c:
        try:
            return safe(preview(c))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None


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
    return HTMLResponse(html.replace('<main>', '<main data-history>')
                        .replace('V3 联调', 'V1.4 预检与历史回放').replace('V3　/　研判联调', '91　/　V1.4 预检与历史回放')
                        .replace('新建运行会产生模型费用。前三环节写演示宽表，完整流程写模拟任务与表单，不发布报告。',
                                 '只读 · 仅展示已完成的前三环节。未启动新任务，不产生费用。'))


@app.get('/runs')
def recent():
    with connect() as c:
        return c.execute("SELECT j.id AS run_id,h.doc->>'created_at' AS created_at" + SOURCE
                         + ' ORDER BY created_at DESC LIMIT 30').fetchall()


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
