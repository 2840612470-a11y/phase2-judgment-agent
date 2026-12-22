import os
import sys
from pathlib import Path

import pytest
from judgment_agent.core.config import load_config
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.core.tables import metadata
from sqlalchemy import event
from sqlalchemy.engine import make_url


def check_test_url(url):
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or not url.port or url.query or url.username != "judgment_test"
            or url.database != "judgment_test"
            or any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS"))):
        raise ValueError("仅允许显式端口的本机 judgment_test 专库和同名账号，禁止连接覆盖")


def check_test_connection(conn):
    url = conn.engine.url
    check_test_url(url)
    identity = conn.exec_driver_sql(
        "SELECT host(inet_server_addr()), inet_server_port(), current_database(), "
        "current_user, session_user, current_setting('judgment.test_scope', true)"
    ).one()
    if tuple(identity) != (url.host, url.port, url.database, url.username, url.username, "isolated"):
        raise ValueError("实际连接不符或缺少 judgment.test_scope=isolated 隔离标记")

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(scope="session")
def _db():
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    target = make_url(dsn)
    check_test_url(target)
    with pytest.MonkeyPatch.context() as env:
        env.setenv("JUDGMENT_DATABASE_DSN", dsn)
        db = create_db(load_config())
        try:
            if db.engine.url != target:
                raise ValueError("应用连接与隔离测试库不一致")
            event.listen(db.engine, "begin", check_test_connection)
            create_schema(db)
            yield db
        finally:
            db.engine.dispose()


def _clear_tables(engine, tables):
    with engine.begin() as conn:
        check_test_connection(conn)
        if tables is metadata:
            from judgment_agent.core import tables as core

            allowed = (*core.CONFIG_TABLES, core.flow_run, core.flow_job, core.flow_wait,
                       core.run_event, core.dry_draft)
        else:
            from demo.business_service import store

            if tables is not store.metadata:
                raise ValueError("未登记的测试元数据")
            allowed = (store.wide, store.event, store.baseline, store.task, store.task_form,
                       store.write_receipt)
        if set(tables.tables.values()) != set(allowed):
            raise ValueError("未登记的测试表，拒绝清理")
        names = ", ".join(conn.dialect.identifier_preparer.format_table(t) for t in allowed)
        conn.exec_driver_sql(f"TRUNCATE TABLE {names} RESTRICT")


@pytest.fixture
def db(_db):
    _clear_tables(_db.engine, metadata)
    yield _db


@pytest.fixture
def business_engine(_db):
    from demo.business_service.store import init_db as init_business_db
    from demo.business_service.store import metadata as business_metadata
    from demo.business_service.store import seed_business

    engine = _db.engine
    init_business_db(engine)
    _clear_tables(engine, business_metadata)
    seed_business(engine)
    yield engine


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
