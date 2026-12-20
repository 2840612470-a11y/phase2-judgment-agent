import pytest
from judgment_agent.workflows.conditions import CONDITIONS, evaluate_condition
from judgment_agent.workflows.rules import (
    RuleContext,
    RuleFailure,
    assemble_forms,
    build_assignment_plan,
    release_decision,
)


def ctx(**over):
    base = {"run_id": "r1", "tenant_id": "demo", "event_id": "EVT-CORN-001", "mode": "execute",
            "language": "zh",
            "state": {"business_version": "v1", "reports": [
                {"analyst_id": "market_1", "agent": "market_analyst"},
                {"analyst_id": "data_1", "agent": "data_analyst"}]},
            "outputs": {}, "sink": object()}
    base.update(over)
    return RuleContext(**base)


def test_conditions_registry_and_eval():
    assert set(CONDITIONS) >= {"related", "confidence_gte", "confidence_lt", "decision"}
    assert evaluate_condition(None, {}) is True
    assert evaluate_condition({"name": "related", "params": {"value": True}},
                              {"related": True}) is True
    assert evaluate_condition({"name": "decision", "params": {"value": "approved"}},
                              {"decision": "approved"}) is True


def test_release_decision_thresholds():
    assert release_decision(ctx(outputs={"initial_judge": {"related": True, "confidence": 95}}),
                            {"threshold": 80})["decision"] == "approved"
    assert release_decision(ctx(outputs={"initial_judge": {"related": True, "confidence": 40}}),
                            {"threshold": 80})["decision"] == "needs_human"
    assert release_decision(ctx(outputs={"initial_judge": {"related": False, "confidence": 95}}),
                            {"threshold": 80})["decision"] == "rejected"
    with pytest.raises(RuleFailure):
        release_decision(ctx(outputs={}), {"threshold": 80})


def test_assignment_plan_units_are_deterministic_and_unique():
    plan = build_assignment_plan(ctx(outputs={"split_topics": {"topics": [
        {"topic_no": 1}, {"topic_no": 2}]}}), {})
    keys = [unit["unit_key"] for unit in plan["units"]]
    assert keys == ["v1:1:market_1", "v1:1:data_1", "v1:2:market_1", "v1:2:data_1"]
    assert len(set(keys)) == 4


def test_topic_claims_require_full_coverage():
    context = ctx(outputs={'split_topics': {'topics': [{'topic_no': 1}, {'topic_no': 2}]}})
    first, second = context.state['reports']
    first['topic_nos'] = [1]
    second['topic_nos'] = [2]
    assert [u['unit_key'] for u in build_assignment_plan(context, {})['units']] == [
        'v1:1:market_1', 'v1:2:data_1']
    second['topic_nos'] = [1]
    with pytest.raises(RuleFailure):
        build_assignment_plan(context, {})


class _Sink:
    def __init__(self, groups):
        self.groups = groups

    def read_form(self, task_id, *, business_version):
        return {"task_id": task_id, "business_version": business_version, "groups": self.groups}


def test_assemble_forms_requires_all_groups_and_units():
    groups = {"event": {}, "snapshot": {}, "task": {}, "topics": {}, "analyst_plan": {},
              "analyst_results": {"v1:1:a": {"topic_no": 1, "summary": "ok"}},
              "dispatch_log": [], "evaluation": []}
    base = ctx(outputs={"ensure_task": {"task_id": "T1"},
                        "plan_assignment": {"units": [{"unit_key": "v1:1:a"}]}},
               sink=_Sink(groups))
    assert assemble_forms(base, {})["consistent"] is True
    bad_groups = dict(groups)
    bad_groups.pop("evaluation")
    with pytest.raises(RuleFailure):
        assemble_forms(ctx(outputs={"ensure_task": {"task_id": "T1"},
                                    "plan_assignment": {"units": [{"unit_key": "v1:1:a"}]}},
                           sink=_Sink(bad_groups)), {})
    missing_unit = dict(groups, analyst_results={})
    with pytest.raises(RuleFailure):
        assemble_forms(ctx(outputs={"ensure_task": {"task_id": "T1"},
                                    "plan_assignment": {"units": [{"unit_key": "v1:1:a"}]}},
                           sink=_Sink(missing_unit)), {})
