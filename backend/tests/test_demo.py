from judgment_agent.workflows.inventory import workflow


def test_gap():
    result = workflow.run(input={"stock": 300})
    assert result.content == {"status": "DRAFT", "stock_days": 3, "gap": 400, "source": "MOCK-001"}


def test_blocked():
    result = workflow.run(input={"stock": -1})
    assert result.content == {"status": "BLOCKED"}
    assert len(result.step_results) == 1
