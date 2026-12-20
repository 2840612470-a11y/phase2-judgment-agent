import pytest
from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_run, flow_wait
from judgment_agent.runtime.engine import on_job_done, start_run
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.runtime.waits import ConflictError, PermissionDenied, submit_decision
from sqlalchemy import select

OPS = Actor(tenant_id="demo", user_id="ops", role="operator")
VIEWER = Actor(tenant_id="demo", user_id="viewer", role="viewer")
OTHER = Actor(tenant_id="other", user_id="x", role="operator")


def _wait(db, run_id):
    with db.session_factory() as session:
        return session.execute(select(flow_wait).where(
            flow_wait.c.run_id == run_id)).mappings().first()


def test_duplicate_and_conflicting_decisions(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    config = AppConfig()
    run_id = start_run(db, config, tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment",
                       scenario="low_confidence")
    q = JobQueue(db, config.queue)
    outputs = {"classify": {"related": True, "confidence": 40},
               "graph_path": {"path": []},
               "initial_judge": {"related": True, "confidence": 40},
               "release_gate": {"decision": "needs_human"}}
    while True:
        jobs = q.claim()
        if not jobs:
            break
        for job in jobs:
            result = outputs.get(job.node_id, {"related": True, "confidence": 40})
            q.complete(job.job_id, result)
            on_job_done(db, config, job, result)
    wait = _wait(db, run_id)
    assert wait is not None and wait["status"] == "pending"

    with pytest.raises(PermissionDenied):
        submit_decision(db, config, run_id=run_id, wait_id=wait["wait_id"],
                        decision="approve", actor=VIEWER)
    with pytest.raises(PermissionDenied):
        submit_decision(db, config, run_id=run_id, wait_id=wait["wait_id"],
                        decision="approve", actor=OTHER)

    submit_decision(db, config, run_id=run_id, wait_id=wait["wait_id"],
                    decision="approve", actor=OPS)
    duplicate = submit_decision(db, config, run_id=run_id, wait_id=wait["wait_id"],
                                decision="approve", actor=OPS)
    assert duplicate["status"] == "approved"
    with pytest.raises(ConflictError):
        submit_decision(db, config, run_id=run_id, wait_id=wait["wait_id"],
                        decision="reject", actor=OPS)
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] != "cancelled"
