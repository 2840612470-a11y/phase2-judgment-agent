"""仅本机启动：在基座之外注入模拟 Java 路由。"""
from demo.business_service.public_api import routes
from demo.business_service.preview_scope import PREVIEW_SCOPE

EVENT_SCOPE = {key: source for key, source in PREVIEW_SCOPE.items() if key[0] == 'event_library'}
from judgment_agent.runtime import demo_api


def console_app():
    from demo.business_service.local_contract import install_check
    app = demo_api.preview_app(routes, console=True, preview_scope=EVENT_SCOPE)
    from demo.business_service.local_console import install_console
    install_check(app, demo_api.connect)
    install_console(app, demo_api.connect, app.state.console_key)
    return app


def preview_app():
    return demo_api.preview_app(routes, preview_scope=EVENT_SCOPE)


def trial_app():
    return demo_api.trial_app(routes)
