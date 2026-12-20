import json

import pytest
from judgment_agent.core.config import AppConfig
from judgment_agent.tools.registry import ToolBuildContext, ToolConfigError, build_tools

CTX = ToolBuildContext(tenant_id="demo", user_id="ops", run_id="run-1", config=AppConfig())


def test_configured_http_tool():
    from dataclasses import replace
    from judgment_agent.agents.factory import build_capability_tools
    reads = []
    ctx = replace(CTX, extra=dict(event_id='E1', http_reads=reads,
                                http_get=lambda path: {'path': path}))
    cfg = dict(method='GET', path='/demo/sample/{id}', parameter='id',
               description='按事件查询', service='business', binding='event_id')
    cap = dict(kind='http', code='lookup', config=cfg)
    tool, = build_capability_tools([cap], ctx)
    assert tool.name == 'lookup' and tool.parameters['required'] == ['id']
    assert json.loads(tool.entrypoint(id='E1')) == {'path': '/demo/sample/E1'}
    with pytest.raises(ValueError):
        tool.entrypoint(id='E2')
    assert len(reads) == 1
    for path in ('https://other/{id}', '/demo/../{id}', '/demo/test/{wrong}'):
        with pytest.raises(ToolConfigError):
            build_capability_tools([dict(cap, config=dict(cfg, path=path))], ctx)


def test_indicator_tools_are_offline_and_marked_synthetic():
    tools = build_tools(["indicator"], CTX)
    by_name = {tool.__name__: tool for tool in tools}
    result = json.loads(by_name["indicator_query"]("C51"))
    assert result["value"] == 2380 and result["source"] == "SYNTHETIC"
    hits = json.loads(by_name["indicator_search"]("到港"))
    assert hits["source"] == "SYNTHETIC"
    unknown = json.loads(by_name["indicator_query"]("NOPE"))
    assert unknown["error"] == "unknown_indicator"


def test_unknown_tool_rejected():
    with pytest.raises(ToolConfigError):
        build_tools(["shell_exec"], CTX)


def test_calculator_limited_subset():
    tools = build_tools(["calculator"], CTX)
    assert len(tools) == 1
