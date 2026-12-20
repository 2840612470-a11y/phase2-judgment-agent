import json
import re

from agno.tools.function import Function
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from agno.tools.calculator import CalculatorTools

from judgment_agent.core.config import AppConfig
from judgment_agent.tools.indicator import indicator_query, indicator_search


class ToolConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ToolBuildContext:
    tenant_id: str
    user_id: str
    run_id: str
    config: AppConfig
    grants: frozenset[str] = field(default_factory=frozenset)
    extra: dict[str, Any] = field(default_factory=dict)


def build_http_tool(ctx: ToolBuildContext, cap: dict) -> Function:
    cfg = cap['config']
    name, key = cap['code'], cfg.get('parameter', '')
    path = cfg.get('path', '')
    if (ctx.tenant_id != 'demo' or cfg.get('service') != 'business' or cfg.get('method') != 'GET'
            or cfg.get('binding') != 'event_id' or not cfg.get('description')
            or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', name)
            or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}', key)
            or not re.fullmatch(r'/demo/(?:[A-Za-z0-9_-]+/)+' + re.escape('{' + key + '}'), path)
            or not callable(ctx.extra.get('http_get'))):
        raise ToolConfigError('HTTP 查询配置或执行上下文无效')

    def invoke(**args) -> str:
        value = args.get(key)
        if (set(args) != {key} or not isinstance(value, str) or value != ctx.extra.get('event_id')
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value)):
            raise ValueError('查询参数必须匹配当前事件')
        data = ctx.extra['http_get'](path.replace('{' + key + '}', value))
        ctx.extra['http_reads'].append({'tool': name, 'arguments': args, 'result': data})
        return json.dumps(data, ensure_ascii=False)

    return Function(name=name, description=cfg['description'], entrypoint=invoke,
                    skip_entrypoint_processing=True, parameters={
                        'type': 'object', 'properties': {key: {'type': 'string', 'description': '当前事件编号'}},
                        'required': [key], 'additionalProperties': False})


def _build_calculator(ctx: ToolBuildContext, params: dict) -> list[Any]:
    include = params.get("include") or ["divide", "multiply", "subtract"]
    allowed = {"add", "subtract", "multiply", "divide"}
    if not set(include) <= allowed:
        raise ToolConfigError(f"计算器工具越界: {include}")
    return [CalculatorTools(include_tools=list(include))]


def _build_indicator(ctx: ToolBuildContext, params: dict) -> list[Any]:
    return [indicator_search, indicator_query]


def _build_graph_http(ctx: ToolBuildContext, params: dict) -> list[Any]:
    def graph_impact_path(event_id: str) -> str:
        """离线合成：返回从事件出发的影响路径。"""
        return json.dumps({"event_id": event_id, "path": ["玉米到港量", "C51", "现货价"],
                           "source": "SYNTHETIC"}, ensure_ascii=False)

    graph_impact_path.__name__ = "graph_impact_path"
    return [graph_impact_path]


def _build_data_search_mcp(ctx: ToolBuildContext, params: dict) -> list[Any]:
    from judgment_agent.core.config import require_env, resolve_secret_ref
    from judgment_agent.tools.authz import intersect_tools, require_tool_allowed
    from judgment_agent.tools.mcp_client import McpClient

    if not ctx.grants:
        return []
    endpoint = require_env(params.get("endpoint_env", "DATA_SEARCH_MCP_ENDPOINT"))
    token = resolve_secret_ref(params.get("credential_ref", "env:DATA_SEARCH_MCP_TOKEN")) or ""
    client = McpClient(endpoint=endpoint, token=token,
                       timeout=float(params.get("timeout_seconds", 60)))
    client.initialize()
    discovered = client.list_tools()
    role = ctx.extra.get("agent_role", "")
    agent_scope = set(params.get("role_scopes", {}).get(role, []))
    result = intersect_tools(
        discovered=discovered, whitelist=params.get("whitelist", []), agent_scope=agent_scope,
        tenant_grant=params.get("whitelist", []), user_grant=ctx.grants,
    )
    grant_provider = ctx.extra.get("grant_provider")

    def mcp_call(tool_name: str, arguments_json: str = "{}") -> str:
        """按已授权工具名调用 MCP；未授权在发出请求前拒绝。"""
        current = grant_provider() if callable(grant_provider) else result.allowed
        require_tool_allowed(tool_name, current)
        arguments = json.loads(arguments_json or "{}")
        return json.dumps(client.call_tool(tool_name, arguments), ensure_ascii=False)

    mcp_call.__name__ = "mcp_call"
    return [mcp_call]


TOOL_BUILDERS: dict[str, Callable[[ToolBuildContext, dict], list[Any]]] = {
    "calculator": _build_calculator,
    "indicator": _build_indicator,
    "graph-http": _build_graph_http,
    "data-search-mcp": _build_data_search_mcp,
}


def build_tools(names: Iterable[str], ctx: ToolBuildContext) -> list[Any]:
    result: list[Any] = []
    for name in names:
        builder = TOOL_BUILDERS.get(name)
        if builder is None:
            raise ToolConfigError(f"未注册工具: {name}")
        result.extend(builder(ctx, {}))
    return result
