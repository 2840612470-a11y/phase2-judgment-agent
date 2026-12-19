"""仅供本地测试。未接入 UAP，不可对外开放。"""
from agno.os import AgentOS

from judgment_agent.workflows.inventory import workflow

app = AgentOS(name="Judgment Demo", workflows=[workflow], telemetry=False).get_app()

if __name__ == "__main__":
    for stock in (300, -1):
        result = workflow.run(input={"stock": stock})
        print(stock, result.status, result.content)
