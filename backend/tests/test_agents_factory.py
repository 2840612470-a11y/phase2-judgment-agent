import pytest
from agno.agent import Agent
from judgment_agent.agents.factory import build_agent, describe_mounts
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import seed_demo
from judgment_agent.core.snapshot import agent_spec, build_snapshot
from judgment_agent.skills.resolver import SkillError
from judgment_agent.tools.registry import ToolConfigError


@pytest.fixture
def snapshot(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        return build_snapshot(session, tenant_id="demo", flow_code="corn-judgment")


def test_build_agent_from_snapshot(snapshot, mcp_env):
    spec = agent_spec(snapshot, "data_analyst")
    agent = build_agent(spec, tenant_id="demo", user_id="ops", run_id="r1",
                        config=AppConfig(), grants=frozenset(), role="data_analyst",
                        outputs={"default": '{"summary": "ok"}'})
    assert isinstance(agent, Agent)


def test_unknown_skill_or_capability_rejected(snapshot, mcp_env):
    spec = dict(agent_spec(snapshot, "data_analyst"), skills=["../escape"])
    with pytest.raises(SkillError):
        build_agent(spec, tenant_id="demo", user_id="ops", run_id="r1",
                    config=AppConfig(), grants=frozenset(), role="data_analyst", outputs={})
    spec2 = dict(agent_spec(snapshot, "data_analyst"),
                 capabilities=[{"code": "shell", "version": 1, "kind": "tool", "config": {}}])
    with pytest.raises(ToolConfigError):
        build_agent(spec2, tenant_id="demo", user_id="ops", run_id="r1",
                    config=AppConfig(), grants=frozenset(), role="data_analyst", outputs={})


def test_describe_mounts_lists_declared_resources(snapshot):
    mounts = describe_mounts(agent_spec(snapshot, "data_analyst"))
    assert mounts["skills"] == ["corn-analysis-demo"]
    assert [c["code"] for c in mounts["capabilities"]] == ["indicator", "data-search-mcp"]
