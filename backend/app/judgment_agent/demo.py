"""配置 DEEPSEEK_BASE_URL 后在 backend 执行 uv run --frozen python app/judgment_agent/demo.py。
密钥使用 DEEPSEEK_API_KEY 或终端隐藏输入。
"""

import json
import logging
import os
import time
from getpass import getpass
from pathlib import Path

from agno.agent import Agent
from agno.models.deepseek import DeepSeek
from agno.skills import LocalSkills, Skills
from agno.tools.calculator import CalculatorTools

MODEL = "deepseek-v4-pro-0813"
URL = os.getenv("DEEPSEEK_BASE_URL")
SKILLS = Path(__file__).resolve().parent / "skills"
QUESTION = "模拟库存300件，日耗100件，供应中断7天且无补货。请研判缺口和风险，提出建议。"


def build(key):
    return Agent(
        name="库存风险研判助手",
        model=DeepSeek(id=MODEL, base_url=URL, api_key=key, timeout=60, max_retries=0),
        skills=Skills(loaders=[LocalSkills(str(SKILLS))]),
        tools=[CalculatorTools(include_tools=["divide", "multiply", "subtract"])],
        instructions="先调用 get_skill_instructions 读取 inventory-demo，再按技能逐项调用计算器，依据返回值作答。",
        tool_call_limit=7,
        telemetry=False,
    )


def validate(run):
    # 固定验收场景。只验证模型实际执行过的工具，不以最终文本替代轨迹。
    calls = run.tools or []
    if run.status.value.lower() != "completed" or not calls:
        raise ValueError("run")
    first = calls[0]
    if (
        first.tool_name != "get_skill_instructions"
        or first.tool_call_error
        or first.tool_args.get("skill_name") != "inventory-demo"
        or "INV-07" not in first.result
    ):
        raise ValueError("skill")
    stock, daily, period = 300, 100, 7
    demand = daily * period
    gap = max(0, demand - stock)
    expected = {
        "divide": (stock, daily, stock / daily),
        "multiply": (daily, period, demand),
        "subtract": (demand, stock, demand - stock),
    }
    for call in calls[1:]:
        if call.tool_call_error or call.tool_name not in expected:
            raise ValueError("tool")
        a, b, value = expected.pop(call.tool_name)
        args = (float(call.tool_args["a"]), float(call.tool_args["b"]))
        if args != (a, b) and not (call.tool_name == "multiply" and args == (b, a)):
            raise ValueError("arguments")
        if json.loads(call.result)["result"] != value:
            raise ValueError("calculation")
    if expected:
        raise ValueError("missing tool")
    answer = json.loads(run.content)
    action = answer.pop("action")
    if (
        not isinstance(action, str)
        or not action.strip()
        or answer
        != {
            "rule": "INV-07",
            "days": stock / daily,
            "demand": demand,
            "gap": gap,
            "risk": "高" if gap else "低",
        }
    ):
        raise ValueError("answer")
    return {"status": "DRAFT", **answer, "action": action}


def main():
    if not URL or not URL.startswith("https://"):
        raise SystemExit("请先设置 HTTPS 模型网关 DEEPSEEK_BASE_URL")
    logging.disable(logging.CRITICAL)
    key = os.getenv("DEEPSEEK_API_KEY") or getpass("DeepSeek API Key: ")
    start = time.monotonic()
    try:
        run = build(key).run(QUESTION)
        print(MODEL, run.status, round(time.monotonic() - start, 2), "s")
        print(
            [t.tool_name for t in run.tools or []],
            getattr(run.metrics, "total_tokens", None),
        )
        print(json.dumps(validate(run), ensure_ascii=False).replace(key, "[redacted]"))
    except Exception as exc:  # noqa: BLE001 - CLI 边界仅输出错误类型，避免泄漏网关响应
        print("BLOCKED", type(exc).__name__, getattr(exc, "status_code", None))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
