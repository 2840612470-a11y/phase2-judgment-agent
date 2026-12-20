from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_run, flow_wait
from judgment_agent.runtime.dispatch import register_reports
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.worker import run_once
from sqlalchemy import select

OPS = Actor(tenant_id="demo", user_id="ops", role="operator")


def test_scenario_a_main_chain(db, business_client, mcp_env):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    config = AppConfig()
    run_id = start_run(db, config, tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment")
    report_wait = None
    for _ in range(40):
        run_once(db, config, client=business_client)
        with db.session_factory() as session:
            waits = session.execute(select(flow_wait).where(
                flow_wait.c.run_id == run_id)).mappings().all()
        report_wait = next((w for w in waits if w["kind"] == "report"
                            and w["status"] == "pending"), None)
        if report_wait:
            break
    assert report_wait is not None
    register_reports(db, config, run_id=run_id, wait_id=report_wait["wait_id"],
                     reports=[{"analyst_id": "market_1", "agent": "market_analyst"},
                              {"analyst_id": "data_1", "agent": "data_analyst"}],
                     actor=OPS)
    for _ in range(60):
        if run_once(db, config, client=business_client) == 0:
            break
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] == "completed"
    assert run["handoff_status"] == "READY_FOR_REPORT"
    assert run["handoff_status"] != "published"
    assert run["state"]["outputs"].get("assemble_forms", {}).get("consistent") is True
    assert business_client.write_requests > 0
