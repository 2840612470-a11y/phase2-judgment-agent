import pytest
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import seed_demo, stage_corn_draft
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.core.tables import agent_version, model
from judgment_agent.workflows.assembly import assemble_agents, freeze_agents

KEY = {'tenant_id': 'demo', 'flow_code': 'corn-judgment', 'version': 2}
ROLES = {'classifier', 'graph_analyst', 'initial_judge'}


def test_agent_scope(db):
    with db.session_factory.begin() as session:
        seed_demo(session)
        stage_corn_draft(session, version=2)
        with pytest.raises(ValueError):
            freeze_agents(session, KEY)
        with pytest.raises(ValueError):
            freeze_agents(session, {**KEY, 'tenant_id': 'other'}, preview=True)
        frozen = freeze_agents(session, KEY, preview=True)
        assert set(frozen['agents']) == ROLES
        assert frozen['agents']['classifier']['skills'] == ['judgment-demo']
        digest = snapshot_digest(frozen)
        ctx = {'config': AppConfig(), 'user_id': 'u', 'run_id': 'run', 'grants': frozenset(),
               'allowed_skills': {'judgment-demo'}, 'allowed_tools': {'calculator', 'graph-http'}}
        with pytest.raises(PermissionError):
            assemble_agents(frozen, digest, KEY, **{**ctx, 'allowed_tools': set()})
        with pytest.raises(ValueError):
            assemble_agents(frozen, digest, KEY, **ctx)
        workflow = assemble_agents(frozen, digest, KEY, allow_offline_test=True, **ctx)
        assert [s.agent.id for s in workflow.steps[0].steps] == ['classifier', 'graph_analyst']
        assert workflow.steps[1].agent.id == 'initial_judge'
        assert workflow.steps[0].steps[0].agent.tools
        assert workflow.steps[0].steps[0].agent.skills
        session.execute(agent_version.update().values(instructions='changed'))
        assert snapshot_digest(frozen) == digest
        assert snapshot_digest(freeze_agents(session, KEY, preview=True)) != digest
        session.execute(model.update().values(authorized=False))
        with pytest.raises(ValueError):
            freeze_agents(session, KEY, preview=True)
