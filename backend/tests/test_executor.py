import pytest
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import seed_demo
from judgment_agent.core.snapshot import build_snapshot
from judgment_agent.models.offline import offline_output
from judgment_agent.runtime.executor import ExecutionContext, NodeExecutionError, NodeExecutor


def make_ctx(db, scenario="default"):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        snapshot = build_snapshot(session, tenant_id="demo", flow_code="corn-judgment")
    return ExecutionContext(run_id="run-1", tenant_id="demo", user_id="ops",
                            event_id="EVT-CORN-001", mode="execute", language="zh",
                            scenario=scenario, snapshot=snapshot, config=AppConfig(), db=db,
                            state={}, outputs={})


def test_offline_agent_node_returns_contract_valid_output(db):
    ctx = make_ctx(db)
    executor = NodeExecutor(ctx, sink=None)
    node = {"id": "classify", "type": "AGENT", "agent": "classifier"}
    out = executor.execute(node, {"event_id": "EVT-CORN-001"})
    assert out["related"] is True and out["confidence"] == 95


def test_low_confidence_scenario(db):
    ctx = make_ctx(db, scenario="low_confidence")
    out = NodeExecutor(ctx, sink=None).execute(
        {"id": "classify", "type": "AGENT", "agent": "classifier"}, {})
    assert out["confidence"] == 40


def test_function_node_rejects_unknown(db):
    ctx = make_ctx(db)
    with pytest.raises(NodeExecutionError):
        NodeExecutor(ctx, sink=None).execute(
            {"id": "x", "type": "FUNCTION", "function": "nope"}, {})


def test_human_node_not_executable(db):
    ctx = make_ctx(db)
    with pytest.raises(NodeExecutionError):
        NodeExecutor(ctx, sink=None).execute({"id": "h", "type": "HUMAN"}, {})


def test_offline_output_unknown_role_defaults():
    assert offline_output("classifier")["related"] is True
