from judgment_agent.core.seed import DEMO_TENANT, publish_flow, seed_demo
from judgment_agent.core.seed_data import build_flow_v1_graph
from judgment_agent.core.tables import agent_version, orchestration, model
from sqlalchemy import func, select


def test_seed_is_idempotent(db):
    with db.session_factory() as session:
        first = seed_demo(session)
        session.commit()
        second = seed_demo(session)
        session.commit()
    assert first.inserted["model"] > 0
    assert sum(second.inserted.values()) == 0


def test_publish_flow_increments_version(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        version = publish_flow(session, tenant_id=DEMO_TENANT, flow_code="corn-judgment",
                               graph=build_flow_v1_graph())
        session.commit()
        count = session.scalar(select(func.count()).select_from(orchestration).where(
            orchestration.c.flow_code == "corn-judgment"))
    assert version >= 2 and count == version


def test_snapshot_uses_versioned_node_rows(db):
    from judgment_agent.core.snapshot import build_snapshot
    from judgment_agent.core.tables import orchestration_node
    with db.session_factory() as session:
        seed_demo(session)
        graph = build_flow_v1_graph()
        graph['nodes'][0]['params'] = {'marker': 'v2'}
        args = dict(tenant_id=DEMO_TENANT, flow_code='corn-judgment')
        publish_flow(session, graph=graph, **args)
        assert build_snapshot(session, **args)['graph'] == graph
        assert build_snapshot(session, flow_version=1, **args)['graph'] == build_flow_v1_graph()
        assert session.scalar(select(func.count()).select_from(orchestration_node)) == 2 * len(graph['nodes'])


def test_seed_has_offline_model_and_agents(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        rows = session.execute(select(model.c.code, model.c.provider)).all()
        agents = session.execute(select(agent_version.c.agent_code)).scalars().all()
    assert ("offline-mock", "offline") in rows
    assert {"classifier", "graph_analyst", "initial_judge", "topic_splitter",
            "market_analyst", "data_analyst", "cross_analyst", "card_checker"} <= set(agents)
