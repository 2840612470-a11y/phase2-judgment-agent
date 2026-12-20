from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_job, flow_run
from judgment_agent.runtime.engine import advance_run, on_job_done, start_run
from judgment_agent.runtime.queue import JobQueue
from sqlalchemy import select

DEFAULT_RESULTS = {
    "start": {"started": True},
    "classify": {"related": True, "confidence": 95, "reason": "影响供给"},
    "graph_path": {"path": ["玉米到港量", "C51", "现货价"], "source": "SYNTHETIC"},
    "initial_judge": {"related": True, "confidence": 95, "reason": "偏紧"},
    "release_gate": {"decision": "approved"},
    "ensure_task": {"task_id": "TASK-1", "business_version": "v1", "persisted": True},
    "read_baseline": {"baseline": {"split_limit": 1, "indicators": [{"code": "C51"}]},
                      "task_id": "TASK-1", "business_version": "v1"},
    "split_topics": {"topics": [{"topic_no": 1, "title": "题 1"}]},
    "plan_assignment": {"task_version": "v1", "units": []},
    "analyst_units": {"summary": "ok", "fields": {"topic_no": 1}, "evidence": []},
    "assemble_forms": {"groups": ["event"], "units": 0, "consistent": True,
                       "persisted": True},
    "cross_review": {"decision": "pass", "reason": "一致"},
    "check_card": {"decision": "pass", "reason": "一致"},
    "finalize_handoff": {"handoff_status": "READY_FOR_REPORT", "published": False},
    "end_unrelated": {"outcome": "unrelated"},
}


def _drive(db, config, overrides=None):
    results = dict(DEFAULT_RESULTS)
    results.update(overrides or {})
    q = JobQueue(db, config.queue)
    while True:
        jobs = q.claim()
        if not jobs:
            return
        for job in jobs:
            result = results.get(job.node_id, {})
            q.complete(job.job_id, result)
            on_job_done(db, config, job, result)


def test_unrelated_event_ends_before_judge(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    config = AppConfig()
    run_id = start_run(db, config, tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment",
                       scenario="unrelated")
    # start_run 只为入口节点 start 入队一个 job
    with db.session_factory() as session:
        jobs = session.execute(select(flow_job).where(
            flow_job.c.run_id == run_id)).mappings().all()
    assert len(jobs) == 1 and jobs[0]["node_id"] == "start"
    _drive(db, config, {
        "classify": {"related": False, "confidence": 90, "reason": "不相关"},
    })
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
        state = run["state"]
    assert "end_unrelated" in state["outputs"] and "initial_judge" not in state["outputs"]
    assert run["status"] == "completed"
    assert run["handoff_status"] is None


def test_parallel_join_waits_for_both_branches(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    config = AppConfig()
    run_id = start_run(db, config, tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment")
    q = JobQueue(db, config.queue)
    first = q.claim()
    assert len(first) == 1 and first[0].node_id == "start"
    q.complete(first[0].job_id, {"started": True})
    on_job_done(db, config, first[0], {"started": True})
    parallel = q.claim()
    assert {job.node_id for job in parallel} == {"classify", "graph_path"}
    classify = next(job for job in parallel if job.node_id == "classify")
    graph_path = next(job for job in parallel if job.node_id == "graph_path")
    q.complete(classify.job_id, {"related": True, "confidence": 95})
    on_job_done(db, config, classify, {"related": True, "confidence": 95})
    with db.session_factory() as session:
        mids = session.execute(select(flow_job).where(
            flow_job.c.run_id == run_id)).mappings().all()
    assert "initial_judge" not in {j["node_id"] for j in mids}
    q.complete(graph_path.job_id, {"path": ["C51"]})
    on_job_done(db, config, graph_path, {"path": ["C51"]})
    status = advance_run(db, config, run_id)
    with db.session_factory() as session:
        jobs = session.execute(select(flow_job).where(
            flow_job.c.run_id == run_id)).mappings().all()
    pending_nodes = {j["node_id"] for j in jobs if j["status"] == "queued"}
    assert "initial_judge" in pending_nodes
    assert status == "running"
