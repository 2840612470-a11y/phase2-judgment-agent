import json

import httpx


class McpError(RuntimeError):
    pass


class McpTimeout(McpError):
    pass


class McpAuthError(McpError):
    pass


class McpBusinessError(McpError):
    pass


class McpClient:
    """MCP Streamable HTTP JSON-RPC 客户端（initialize → tools/list → tools/call）。"""

    def __init__(self, endpoint: str, token: str, timeout: float = 60.0):
        self._endpoint = endpoint
        self._last = 0.0
        self._next_id = 0
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "Accept": "application/json, text/event-stream"},
        )

    def _call(self, method: str, params: dict | None, *, notification: bool = False):
        payload: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notification:
            self._next_id += 1
            payload["id"] = self._next_id
        try:
            if self._endpoint == 'http://10.88.24.190:31001/mcp':
                import time
                from threading import Event
                Event().wait(max(0, self._last + 3.5 - time.monotonic()))
            response = self._client.post(self._endpoint, json=payload)
            if self._endpoint == 'http://10.88.24.190:31001/mcp':
                self._last = time.monotonic()
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise McpTimeout("MCP 调用超时") from exc
        except httpx.HTTPError as exc:
            raise McpBusinessError("MCP 请求失败") from exc
        if response.status_code in (401, 403):
            raise McpAuthError("MCP 认证失败")
        if notification:
            if response.status_code not in (200, 202, 204):
                raise McpBusinessError(f"MCP 通知失败: {response.status_code}")
            return None
        if response.status_code != 200:
            raise McpBusinessError(f"MCP 返回非预期状态: {response.status_code}")
        if response.headers.get('mcp-session-id'):
            self._client.headers['Mcp-Session-Id'] = response.headers['mcp-session-id']
        if 'text/event-stream' in response.headers.get('content-type', ''):
            body = next((json.loads(line[5:]) for line in response.text.splitlines()
                         if line.startswith('data:') and line[5:].strip().startswith('{')), {})
        else:
            body = response.json()
        if body.get('id') != self._next_id or (body.get('result') or {}).get('isError'):
            raise McpBusinessError('MCP 返回错误或响应编号不符')
        if "error" in body:
            raise McpBusinessError(f"MCP 业务错误: {body['error'].get('message', 'unknown')}")
        return body.get("result")

    def initialize(self) -> None:
        self._call("initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "judgment-agent", "version": "0.1.0"},
        })
        self._call("notifications/initialized", None, notification=True)

    def list_tools(self) -> list[str]:
        result = self._call("tools/list", {})
        return [tool["name"] for tool in result.get("tools", [])]

    def call_tool(self, name: str, arguments: dict) -> dict:
        result = self._call("tools/call", {"name": name, "arguments": arguments})
        return {"tool": name, "content": result.get("content", []),
                "text": json.dumps(result, ensure_ascii=False)}

    def close(self) -> None:
        self._client.close()
