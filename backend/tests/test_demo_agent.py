import json
from types import SimpleNamespace as NS

import pytest
from judgment_agent.demo import validate


def sample(gap=400):
    tools = [
        NS(
            tool_name="get_skill_instructions",
            tool_args={"skill_name": "inventory-demo"},
            result="INV-07",
            tool_call_error=False,
        )
    ]
    for name, a, b, value in [
        ("divide", 300, 100, 3),
        ("multiply", 100, 7, 700),
        ("subtract", 700, 300, 400),
    ]:
        tools.append(
            NS(
                tool_name=name,
                tool_args={"a": a, "b": b},
                tool_call_error=False,
                result=json.dumps({"result": value}),
            )
        )
    return NS(
        status=NS(value="completed"),
        tools=tools,
        content=json.dumps(
            {
                "rule": "INV-07",
                "risk": "高",
                "action": "建议紧急补货",
                "days": 3,
                "demand": 700,
                "gap": gap,
            }
        ),
    )


def test_valid():
    assert validate(sample())["status"] == "DRAFT"


@pytest.mark.parametrize("index", [0, 1, 2, 3])
def test_missing_call(index):
    run = sample()
    run.tools.pop(index)
    with pytest.raises(ValueError):
        validate(run)


def test_wrong_answer():
    with pytest.raises(ValueError, match="answer"):
        validate(sample(401))
