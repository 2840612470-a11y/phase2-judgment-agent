"""仅本机启动：在基座之外注入模拟 Java 路由。"""
from demo.business_service.public_api import routes
from judgment_agent.runtime import demo_api


def console_app():
    return demo_api.preview_app(routes, console=True)


def preview_app():
    return demo_api.preview_app(routes)


def trial_app():
    return demo_api.trial_app(routes)
