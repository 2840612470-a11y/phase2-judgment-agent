import pytest
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.seed_data import FLOW_CODE
from judgment_agent.core.snapshot import ConfigError, build_snapshot, snapshot_digest


def test_snapshot_resolves_flow_and_agents(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        snap = build_snapshot(session, tenant_id=DEMO_TENANT, flow_code=FLOW_CODE)
    assert snap["flow_version"] == 1
    assert snap["agents"]["classifier"]["model"]["provider"] == "offline"
    assert snap["agents"]["data_analyst"]["skills"] == ["corn-analysis-demo"]
    assert snapshot_digest(snap) == snapshot_digest(snap)


def test_cross_tenant_rejected(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        with pytest.raises(ConfigError):
            build_snapshot(session, tenant_id="other", flow_code=FLOW_CODE)


def test_missing_flow_rejected(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        with pytest.raises(ConfigError):
            build_snapshot(session, tenant_id=DEMO_TENANT, flow_code=FLOW_CODE, flow_version=99)
