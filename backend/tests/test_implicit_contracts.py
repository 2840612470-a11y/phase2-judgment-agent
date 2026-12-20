import pytest
from judgment_agent.core.config import load_config
from judgment_agent.core.seed_data import build_flow_v1_graph
from judgment_agent.validators.contracts import ContractError, validate_node_output
from judgment_agent.workflows.rules import RuleContext, RuleFailure, assemble_forms


class Sink:
    def __init__(self, groups):
        self.groups = groups

    def read_form(self, task_id, *, business_version):
        return {"task_id": task_id, "business_version": business_version, "groups": self.groups}


def _ctx(groups):
    return RuleContext(
        run_id="r", tenant_id="demo", event_id="EVT-CORN-001", mode="execute", language="zh",
        state={},
        outputs={"ensure_task": {"task_id": "T1"},
                 "plan_assignment": {"units": [{"unit_key": "v1:1:a"}]}},
        sink=Sink(groups))


def test_missing_or_bad_data_never_enters_draft():
    with pytest.raises(ContractError):
        validate_node_output("classification", '{"related": true}')
    with pytest.raises(RuleFailure):
        assemble_forms(_ctx({"event": {}, "snapshot": {}, "task": {}, "topics": {},
                             "analyst_plan": {}, "analyst_results": {},
                             "dispatch_log": [], "evaluation": []}), {})


def test_completed_is_not_published_semantics():
    graph = build_flow_v1_graph()
    names = {n.get("function") for n in graph["nodes"]}
    assert "publish" not in names and "handoff_finalize" not in names
    # finalize_handoff 返回 published=False；无发布接口
    assert "publish" not in load_config().model_dump()


def test_no_formal_publish_route():
    from demo.business_service.app import create_app
    routes = {getattr(r, "path", "") for r in create_app().routes}
    assert not any("publish" in path for path in routes)
