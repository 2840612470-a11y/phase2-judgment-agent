import os
import sys
from pathlib import Path

import pytest
from judgment_agent.core.config import load_config
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.core.tables import metadata
from sqlalchemy import create_engine

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(scope="session")
def _db():
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    os.environ["JUDGMENT_DATABASE_DSN"] = dsn
    db = create_db(load_config())
    create_schema(db)
    yield db
    db.engine.dispose()


@pytest.fixture
def db(_db):
    with _db.engine.begin() as conn:
        for table in reversed(list(metadata.sorted_tables)):
            conn.exec_driver_sql(f"TRUNCATE TABLE {table.schema}.{table.name} CASCADE")
    yield _db


@pytest.fixture
def business_engine(_db):
    from demo.business_service.store import init_db as init_business_db
    from demo.business_service.store import metadata as business_metadata
    from demo.business_service.store import seed_business

    engine = create_engine(os.environ["JUDGMENT_TEST_DSN"], pool_pre_ping=True)
    init_business_db(engine)
    with engine.begin() as conn:
        for table in reversed(list(business_metadata.sorted_tables)):
            conn.exec_driver_sql(f"TRUNCATE TABLE {table.schema}.{table.name} CASCADE")
    seed_business(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def business_client(business_engine, monkeypatch):
    from demo.business_service.app import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setenv(
        "DEMO_BUSINESS_TOKENS",
        '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')

    class Adapter:
        """用 TestClient 模拟 BusinessHttpClient 的最小读取/写入接口。"""

        def __init__(self, engine):
            self.c = TestClient(create_app(engine))
            self.write_requests = 0
            self.headers = {"Authorization": "Bearer tok-demo"}

        def read_event(self, event_id):
            return self.c.get(f"/demo/events/{event_id}", headers=self.headers).json()

        def read_baseline(self, *, task_id, event_id, business_version):
            if task_id and not task_id.startswith("dry-"):
                return self.c.get(f"/demo/tasks/{task_id}/inputs",
                                  headers=self.headers).json()
            return self.c.get(f"/demo/events/{event_id}/baseline",
                              params={"business_version": business_version},
                              headers=self.headers).json()

        def read_baseline_preview(self, event_id, business_version="v1"):
            return self.c.get(f"/demo/events/{event_id}/baseline",
                              params={"business_version": business_version},
                              headers=self.headers).json()

        def create_task(self, *, event_id, business_version):
            self.write_requests += 1
            return self.c.post("/demo/tasks", headers=self.headers, json={
                "event_id": event_id, "business_version": business_version}).json()

        def write_analysis(self, *, task_id, business_version, unit_key, fields,
                           idempotency_key):
            self.write_requests += 1
            return self.c.post("/demo/field-updates", headers=self.headers, json={
                "task_id": task_id, "business_version": business_version,
                "unit_key": unit_key, "fields": fields,
                "idempotency_key": idempotency_key}).json()

        def read_form(self, task_id, *, business_version):
            return self.c.get(f"/demo/tasks/{task_id}/form", headers=self.headers).json()

        def verify_write(self, *, task_id, business_version, unit_key, expected_fields):
            form = self.read_form(task_id, business_version=business_version)
            results = form.get("groups", {}).get("analyst_results", {})
            return results.get(unit_key) == expected_fields

    return Adapter(business_engine)


@pytest.fixture
def mcp_env(monkeypatch):
    import threading

    from demo.local_mcp_server.server import make_server

    server = make_server(port=0, token="tok-test")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    monkeypatch.setenv("DATA_SEARCH_MCP_ENDPOINT", f"http://{host}:{port}/")
    monkeypatch.setenv("DATA_SEARCH_MCP_TOKEN", "tok-test")
    yield
    server.shutdown()
    server.server_close()
