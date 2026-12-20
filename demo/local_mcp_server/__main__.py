import os

from demo.local_mcp_server.server import make_server
from judgment_agent.core.config import load_env_file

if __name__ == "__main__":
    load_env_file()
    server = make_server(port=int(os.environ.get("DEMO_LOCAL_MCP_PORT", "18091")))
    server.serve_forever()
