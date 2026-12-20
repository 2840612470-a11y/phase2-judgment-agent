import pytest
from demo.business_service.app import create_app
from demo.business_service.store import task_form
from fastapi.testclient import TestClient
from sqlalchemy import func, select

H = {"Authorization": "Bearer tok-demo"}


@pytest.fixture
def client(business_engine, monkeypatch):
    monkeypatch.setenv(
        "DEMO_BUSINESS_TOKENS",
        '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')
    with TestClient(create_app(business_engine)) as c:
        c.engine = business_engine
        yield c


def _setup_task(client):
    return client.post(
        "/demo/tasks", headers=H,
        json={"event_id": "EVT-CORN-001", "business_version": "v1"}).json()["task_id"]


def _body(task_id, key="k1", fields=None):
    return {"task_id": task_id, "business_version": "v1", "unit_key": "v1:1:data_1",
            "idempotency_key": key,
            "fields": fields or {"topic_no": 1, "summary": "到港量下降", "indicator_value": 2380}}


def test_same_key_same_value_returns_original_receipt(client):
    task_id = _setup_task(client)
    first = client.post("/demo/field-updates", headers=H, json=_body(task_id))
    second = client.post("/demo/field-updates", headers=H, json=_body(task_id))
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["receipt_id"] == second.json()["receipt_id"]
    with client.engine.connect() as conn:
        count = conn.execute(select(func.count()).select_from(task_form)).scalar_one()
    assert count == 1


def test_same_key_different_value_conflicts(client):
    task_id = _setup_task(client)
    assert client.post(
        "/demo/field-updates", headers=H, json=_body(task_id)).status_code == 200
    conflict = client.post(
        "/demo/field-updates", headers=H,
        json=_body(task_id, fields={"topic_no": 1, "summary": "别的值"}))
    assert conflict.status_code == 409


def test_invalid_field_rejects_whole_request(client):
    task_id = _setup_task(client)
    bad = client.post(
        "/demo/field-updates", headers=H,
        json=_body(task_id, fields={"topic_no": 1, "drop_table": "x"}))
    assert bad.status_code == 422
    good = client.post("/demo/field-updates", headers=H, json=_body(task_id))
    assert good.status_code == 200  # 整次拒绝，未占用幂等键
