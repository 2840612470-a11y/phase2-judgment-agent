import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from judgment_agent.core.seed_data import TOOL_NAMES_25

TOOL_NAMES = TOOL_NAMES_25


def _result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def make_server(host="127.0.0.1", port=0, token=None):
    expected = token or os.environ.get("DEMO_LOCAL_MCP_TOKEN", "")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, status, body=None):
            raw = json.dumps(body).encode() if body is not None else b""
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            if raw:
                self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            if self.headers.get("Authorization") != f"Bearer {expected}":
                self._send(401, {"error": "unauthorized"})
                return
            req = json.loads(raw or b"{}")
            method, rid = req.get("method"), req.get("id")
            if method == "initialize":
                self._send(200, _result(rid, {
                    "protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                    "serverInfo": {"name": "local-test-mcp", "version": "0.1.0"}}))
            elif method == "notifications/initialized":
                self._send(202, None)
            elif method == "tools/list":
                self._send(200, _result(rid, {"tools": [{"name": n} for n in TOOL_NAMES]}))
            elif method == "tools/call":
                params = req.get("params", {})
                name = params.get("name")
                if name not in TOOL_NAMES:
                    self._send(200, {"jsonrpc": "2.0", "id": rid,
                                     "error": {"code": -32602, "message": "unknown tool"}})
                    return
                value = {"date_query": "2026-12-20",
                         "inventory_query": "inventory=1200"}.get(name, f"{name}: synthetic ok")
                self._send(200, _result(rid, {"content": [{"type": "text", "text": str(value)}]}))
            else:
                self._send(200, {"jsonrpc": "2.0", "id": rid,
                                 "error": {"code": -32601, "message": "method not found"}})

    return ThreadingHTTPServer((host, port), Handler)
