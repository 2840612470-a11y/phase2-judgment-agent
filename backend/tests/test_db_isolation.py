from unittest.mock import MagicMock, Mock

import conftest
import pytest
from conftest import check_test_connection, check_test_url
from sqlalchemy.engine import make_url

DSN = "postgresql+psycopg://judgment_test@127.0.0.1:55432/judgment_test"


@pytest.mark.parametrize("dsn", [
    DSN.replace("127.0.0.1", "10.88.24.91"), DSN + "?host=other",
    DSN + "?hostaddr=192.0.2.1", DSN + "?service=other", DSN.replace(":55432", ""),
    DSN.replace("/judgment_test", "/judgment"), DSN.replace("judgment_test@", "postgres@"),
])
def test_forbid_unsafe_target(dsn):
    with pytest.raises(ValueError):
        check_test_url(make_url(dsn))


@pytest.mark.parametrize("key", ["PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS"])
def test_no_libpq_override(monkeypatch, key):
    monkeypatch.setenv(key, "override")
    with pytest.raises(ValueError):
        check_test_url(make_url(DSN))


@pytest.mark.parametrize("bad", [0, 1, 2, 3, 4, 5])
def test_mismatch_stops_before_any_write(bad):
    conn = Mock()
    conn.engine.url = make_url(DSN)
    identity = ["127.0.0.1", 55432, "judgment_test", "judgment_test", "judgment_test", "isolated"]
    conn.exec_driver_sql.return_value.one.return_value = identity
    check_test_connection(conn)
    identity[bad] = None
    with pytest.raises(ValueError):
        check_test_connection(conn)
    assert all(c.args[0].strip().startswith("SELECT") for c in conn.exec_driver_sql.call_args_list)


@pytest.mark.parametrize("fixture", [conftest.db, conftest.business_engine])
def test_cleanup_rechecks_marker(monkeypatch, fixture):
    from demo.business_service import store

    monkeypatch.setattr(store, "init_db", Mock())
    monkeypatch.setattr(store, "seed_business", Mock())
    db = MagicMock()
    conn = db.engine.begin.return_value.__enter__.return_value
    conn.engine.url = make_url(DSN)
    conn.exec_driver_sql.return_value.one.return_value = (
        "127.0.0.1", 55432, "judgment_test", "judgment_test", "judgment_test", None
    )
    with pytest.raises(ValueError, match="隔离标记"):
        next(fixture.__wrapped__(db))
    conn.exec_driver_sql.assert_called_once()
    assert conn.exec_driver_sql.call_args.args[0].startswith("SELECT")
    store.seed_business.assert_not_called()


def test_cleanup_rejects_unrelated_metadata():
    from sqlalchemy import MetaData, Table

    engine = MagicMock()
    conn = engine.begin.return_value.__enter__.return_value
    conn.engine.url = make_url(DSN)
    conn.exec_driver_sql.return_value.one.return_value = (
        "127.0.0.1", 55432, "judgment_test", "judgment_test", "judgment_test", "isolated"
    )
    from sqlalchemy.dialects.postgresql import dialect

    conn.dialect = dialect()
    unrelated = MetaData(schema="public")
    Table("unrelated", unrelated)
    with pytest.raises(ValueError, match="未登记"):
        conftest._clear_tables(engine, unrelated)
    assert not any(c.args[0].startswith("TRUNCATE") for c in conn.exec_driver_sql.call_args_list)
