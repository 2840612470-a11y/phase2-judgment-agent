import pytest
from judgment_agent.core.config import AppConfig, ConfigError
from judgment_agent.core.db import create_db
from sqlalchemy import inspect


def test_schema_has_all_tables(db):
    names = set(inspect(db.engine).get_table_names(schema="phase2"))
    expected = {
        "model", "agent", "agent_version", "capability", "capability_version",
        "orchestration", "orchestration_node", "flow_run", "flow_job", "flow_wait", "run_event", "dry_draft",
    }
    assert expected <= names


def test_missing_dsn_rejected(monkeypatch):
    monkeypatch.delenv("JUDGMENT_DATABASE_DSN", raising=False)
    with pytest.raises(ConfigError):
        create_db(AppConfig())
