import os

import pytest
from demo.business_service.app import create_app
from demo.business_service.store import init_db, seed_business
from fastapi.testclient import TestClient
from sqlalchemy import create_engine


@pytest.fixture
def client(monkeypatch):
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    engine = create_engine(dsn)
    init_db(engine)
    seed_business(engine)
    monkeypatch.setenv(
        "DEMO_BUSINESS_TOKENS",
        '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')
    with TestClient(create_app(engine)) as c:
        yield c
    engine.dispose()


H = {"Authorization": "Bearer tok-demo"}


def test_read_event_and_unknown_event(client):
    r = client.get("/demo/events/EVT-CORN-001", headers=H)
    assert r.status_code == 200 and r.json()["variety"] == "玉米"
    assert client.get("/demo/events/NOPE", headers=H).status_code == 404


def test_unauthorized_tenant_rejected(client):
    assert client.get("/demo/events/EVT-CORN-001").status_code == 401
    assert client.get(
        "/demo/events/EVT-CORN-001",
        headers={"Authorization": "Bearer tok-other"}).status_code == 401


def test_baseline_preview_and_form_groups(client):
    preview = client.get("/demo/events/EVT-CORN-001/baseline", headers=H)
    assert preview.status_code == 200 and preview.json()["split_limit"] > 0
    task = client.post("/demo/tasks", headers=H,
                       json={"event_id": "EVT-CORN-001", "business_version": "v1"})
    task_id = task.json()["task_id"]
    again = client.post("/demo/tasks", headers=H,
                        json={"event_id": "EVT-CORN-001", "business_version": "v1"})
    assert again.json()["task_id"] == task_id
    form = client.get(f"/demo/tasks/{task_id}/form", headers=H).json()
    assert set(form["groups"]) == {"event", "snapshot", "task", "topics", "analyst_plan",
                                   "analyst_results", "dispatch_log", "evaluation"}
    assert isinstance(form["groups"]["evaluation"], list)
