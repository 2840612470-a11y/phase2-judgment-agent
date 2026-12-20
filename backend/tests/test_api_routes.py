import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from judgment_agent.api.routes import create_router
from judgment_agent.core.config import load_config
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_wait
from judgment_agent.runtime.engine import on_job_done, start_run
from judgment_agent.runtime.queue import JobQueue
from sqlalchemy import select


@pytest.fixture
def api(db, monkeypatch):
    monkeypatch.setenv("DEMO_API_TOKEN", "tok-api")
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    app = FastAPI()
    app.include_router(create_router(db, load_config()))
    return TestClient(app)


H_OPS = {"X-Demo-User": "ops", "X-Demo-Token": "tok-api"}
H_VIEWER = {"X-Demo-User": "viewer", "X-Demo-Token": "tok-api"}
H_OTHER = {"X-Demo-User": "other", "X-Demo-Token": "tok-api"}


def test_start_and_query_run(api):
    created = api.post("/demo/runs", headers=H_OPS,
                       json={"event_id": "EVT-CORN-001", "flow_code": "corn-judgment"})
    assert created.status_code == 200
    run_id = created.json()["run_id"]
    detail = api.get(f"/demo/runs/{run_id}", headers=H_OPS)
    assert detail.status_code == 200 and detail.json()["run_id"] == run_id
    assert api.get(f"/demo/runs/{run_id}", headers=H_OTHER).status_code == 404


def test_viewer_cannot_resume(api, db):
    config = load_config()
    with db.session_factory() as session:
        run_id = start_run(db, config, tenant_id=DEMO_TENANT, user_id="ops",
                           event_id="EVT-CORN-001", flow_code="corn-judgment",
                           scenario="low_confidence")
    q = JobQueue(db, config.queue)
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
            on_job_done(db, config, job, result)
    with db.session_factory() as session:
        wait = session.execute(select(flow_wait).where(
            flow_wait.c.run_id == run_id)).mappings().first()
    assert wait is not None
    r = api.post(f"/demo/runs/{run_id}/waits/{wait['wait_id']}/decision", headers=H_VIEWER,
                 json={"decision": "approve"})
    assert r.status_code == 403
