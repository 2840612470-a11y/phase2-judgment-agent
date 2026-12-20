from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_job
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.runtime.recovery import rerun_failed_units
from judgment_agent.runtime.worker import run_once
from sqlalchemy import select, text


class _NoopClient:
    write_requests = 0


def test_worker_runs_a_queued_node_and_marks_run(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment")
    assert run_once(db, AppConfig(), client=_NoopClient()) == 1
    with db.session_factory() as session:
        rows = session.execute(select(flow_job).where(
            flow_job.c.run_id == run_id)).mappings().all()
    assert any(r["node_id"] == "start" and r["status"] == "done" for r in rows)
    assert {"classify", "graph_path"} <= {r["node_id"] for r in rows if r["status"] == "queued"}


def test_rerun_failed_units_keeps_idempotency_key(db):
    q = JobQueue(db, AppConfig().queue)
    q.enqueue(run_id="run-x", node_id="analyst_units", unit_key="v1:1:data_1",
              payload={}, idempotency_key="idem-1", max_attempts=1)
    job = q.claim()[0]
    q.fail(job.job_id, {"error": "boom"})
    units = rerun_failed_units(db, AppConfig(), "run-x")
    assert units == ["v1:1:data_1"]
    with db.engine.connect() as conn:
        key = conn.execute(text(
            "SELECT idempotency_key, status FROM phase2.flow_job WHERE job_id=:j"),
            {"j": job.job_id}).mappings().one()
    assert key["idempotency_key"] == "idem-1" and key["status"] == "queued"
