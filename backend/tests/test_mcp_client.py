import json
import threading

import pytest
from demo.local_mcp_server.server import make_server
from judgment_agent.core.seed_data import TOOL_NAMES_25
from judgment_agent.tools.mcp_client import McpAuthError, McpBusinessError, McpClient, McpTimeout

TOKEN = "test-local-mcp-token"


@pytest.fixture
def mcp_server():
    server = make_server(port=0, token=TOKEN)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _, port = server.server_address[:2]
    yield f"http://127.0.0.1:{port}/mcp"
    server.shutdown()
    server.server_close()


def test_initialize_and_list_25_tools(mcp_server):
    client = McpClient(endpoint=mcp_server, token=TOKEN, timeout=5.0)
    client.initialize()
    names = client.list_tools()
    assert names == list(TOOL_NAMES_25) and len(names) == 25
    out = client.call_tool("date_query", {})
    assert "2026-12-20" in json.dumps(out, ensure_ascii=False)
    client.close()


def test_bad_token_raises_auth_error(mcp_server):
    client = McpClient(endpoint=mcp_server, token="wrong-token", timeout=5.0)
    with pytest.raises(McpAuthError):
        client.initialize()
    client.close()


def test_unknown_tool_is_business_error(mcp_server):
    client = McpClient(endpoint=mcp_server, token=TOKEN, timeout=5.0)
    client.initialize()
    with pytest.raises(McpBusinessError):
        client.call_tool("not_a_tool", {})
    client.close()


def test_timeout_classified(monkeypatch):
    def slow(*args, **kwargs):
        raise TimeoutError("slow")

    client = McpClient(endpoint="http://127.0.0.1:1/mcp", token=TOKEN, timeout=0.1)
    monkeypatch.setattr(client._client, "post", slow)
    with pytest.raises(McpTimeout):
        client.initialize()
    client.close()
