"""仅供本地测试。未接入 UAP，不可对外开放。"""
import os

from agno.os import AgentOS

from judgment_agent.api.routes import create_router
from judgment_agent.core.config import load_config, load_env_file
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.workflows.inventory import workflow


def build_app():
    load_env_file()
    app = AgentOS(name="Judgment Demo", workflows=[workflow], telemetry=False).get_app()
    config = load_config()
    if os.environ.get(config.database.dsn_env):
        db = create_db(config)
        if os.getenv("JUDGMENT_INIT_SCHEMA") == "1":
            create_schema(db)
        preview_runs = set() if os.getenv('JUDGMENT_LOCAL_PREVIEW') == '1' else None
        if preview_runs is not None and os.getenv('DEMO_MAAS_PREVIEW') == '1' and 'JUDGMENT_FEATURES__ALLOW_REAL_MODEL' not in os.environ:
            config.features.allow_real_model = True
        app.include_router(create_router(db, config, preview_runs=preview_runs))
        if preview_runs is not None:
            from starlette.middleware.trustedhost import TrustedHostMiddleware
            from starlette.responses import JSONResponse
            app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])

            @app.middleware('http')
            async def local_preview(request, call_next):
                if request.url.path == '/demo/ui' and request.method == 'GET':
                    return await call_next(request)
                if (not request.url.path.startswith('/demo/runs') or
                        request.client.host != '127.0.0.1' or
                        request.headers.get('X-Local-Preview') != 'dry-run' or
                        request.headers.get('origin', '') not in ('', 'http://' + request.headers['host']) or
                        request.headers.get('sec-fetch-site', 'same-origin') != 'same-origin'):
                    return JSONResponse({'detail': '仅支持本机同源试运行'}, status_code=403)
                if request.method == 'POST' and request.url.path == '/demo/runs':
                    body = await request.json()
                    if (body.get('mode') != 'dry-run' or body.get('event_id') != 'EVT-CORN-001'
                            or body.get('flow_code', 'corn-judgment') != 'corn-judgment'):
                        return JSONResponse({'detail': '仅允许样例试运行'}, status_code=403)
                elif request.url.path.removeprefix('/demo/runs/').split('/')[0] not in preview_runs:
                    return JSONResponse({'detail': '仅限本次服务创建的运行'}, status_code=404)
                headers = [(k, v) for k, v in request.scope['headers']
                           if k not in (b'x-demo-user', b'x-demo-token')]
                request.scope['headers'] = headers + [(b'x-demo-user', b'ops'),
                    (b'x-demo-token', os.environ['DEMO_API_TOKEN'].encode())]
                return await call_next(request)
    return app


app = build_app()

if __name__ == "__main__":
    for stock in (300, -1):
        result = workflow.run(input={"stock": stock})
        print(stock, result.status, result.content)
