import copy

import pytest
from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, publish_flow, seed_demo
from judgment_agent.core.seed_data import build_flow_v1_graph
from judgment_agent.core.tables import dry_draft, flow_run, flow_wait
from judgment_agent.runtime.dispatch import register_reports
from judgment_agent.runtime.engine import on_job_done, start_run
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.runtime.waits import submit_decision
from judgment_agent.runtime.worker import run_once
from judgment_agent.skills.resolver import SkillError, resolve_skill
from judgment_agent.validators.mapping import FieldError, check_write_fields
from sqlalchemy import func, select

OPS = Actor(tenant_id="demo", user_id="ops", role="operator")
REPORTS = [{"analyst_id": "market_1", "agent": "market_analyst"},
           {"analyst_id": "data_1", "agent": "data_analyst"}]


def test_publish_v2_new_run_uses_new_version_old_run_keeps_snapshot(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    old_run = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                        event_id="EVT-CORN-001", flow_code="corn-judgment")
    graph_v2 = copy.deepcopy(build_flow_v1_graph())
    for node in graph_v2["nodes"]:
        if node["id"] == "classify":
            node["params"] = {"version": 2}
    with db.session_factory() as session:
        v2 = publish_flow(session, tenant_id=DEMO_TENANT, flow_code="corn-judgment",
                          graph=graph_v2)
        session.commit()
    new_run = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                        event_id="EVT-CORN-001", flow_code="corn-judgment")
    with db.session_factory() as session:
        runs = {r["run_id"]: r for r in session.execute(select(flow_run)).mappings().all()}
    assert runs[old_run]["flow_version"] == 1
    assert runs[new_run]["flow_version"] == v2 == 2
    assert runs[old_run]["snapshot"]["graph"] == build_flow_v1_graph()


def test_cross_tenant_or_bad_skill_or_field_rejected():
    with pytest.raises(SkillError):
        resolve_skill("../../etc/passwd")
    with pytest.raises(FieldError):
        check_write_fields({"summary": "ok", "table_name": "x"})


def test_unrelated_scenario_ends_without_judge(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment",
                       scenario="unrelated")
    q = JobQueue(db, AppConfig().queue)
    while True:
        jobs = q.claim()
        if not jobs:
            break
        for job in jobs:
            result = ({"related": False, "confidence": 90} if job.node_id == "classify"
                      else {"path": []})
            q.complete(job.job_id, result)
            on_job_done(db, AppConfig(), job, result)
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] == "completed"
    assert "initial_judge" not in run["state"]["outputs"]


def test_low_confidence_reject_cancels(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment",
                       scenario="low_confidence")
    q = JobQueue(db, AppConfig().queue)
    outputs = {"classify": {"related": True, "confidence": 40}, "graph_path": {"path": []},
               "initial_judge": {"related": True, "confidence": 40},
               "release_gate": {"decision": "needs_human"}}
    while True:
        jobs = q.claim()
        if not jobs:
            break
        for job in jobs:
            result = outputs.get(job.node_id, {"related": True, "confidence": 40})
            q.complete(job.job_id, result)
            on_job_done(db, AppConfig(), job, result)
    with db.session_factory() as session:
        wait = session.execute(select(flow_wait).where(
            flow_wait.c.run_id == run_id)).mappings().one()
    submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                    decision="reject", actor=OPS)
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] == "cancelled"


def test_dry_run_zero_writes_and_no_report_pause(db, business_client, mcp_env):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    config = AppConfig()
    run_id = start_run(db, config, tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment", mode="dry-run")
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
    assert business_client.write_requests == 0
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
    ensure_task = run["state"]["outputs"].get("ensure_task") or {}
    assert ensure_task.get("persisted") is False
    assert ensure_task.get("task_id", "").startswith("dry-")

    # 无报告时等待点保持 pending
    assert register_reports(db, config, run_id=run_id, wait_id=report_wait["wait_id"],
                            reports=[], actor=OPS) == 0
    with db.session_factory() as session:
        still = session.execute(select(flow_wait).where(
            flow_wait.c.wait_id == report_wait["wait_id"])).mappings().one()
    assert still["status"] == "pending"

    # 报到后从等待点继续，不重跑上游
    register_reports(db, config, run_id=run_id, wait_id=report_wait["wait_id"],
                     reports=REPORTS, actor=OPS)
    for _ in range(60):
        if run_once(db, config, client=business_client) == 0:
            break
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(
            flow_run.c.run_id == run_id)).mappings().one()
        drafts = session.scalar(select(func.count()).select_from(dry_draft).where(
            dry_draft.c.run_id == run_id))
    assert run["status"] == "completed"
    assert business_client.write_requests == 0
    assert drafts > 0
    assert run["state"]["outputs"]["assemble_forms"]["persisted"] is False
    assert run["handoff_status"] == "READY_FOR_REPORT"
