from fastapi.testclient import TestClient
from judgment_agent.runtime.history91 import app


def test_public_source():
    from judgment_agent.runtime.history91 import SOURCE

    assert 'phase2' not in SOURCE and 'mock_business' not in SOURCE
    assert all('public.' + t in SOURCE for t in ('agno_jobs', 'agno_runs', 'agno_sessions', 'judgment_wide'))


def test_local_key():
    import sys

    import pytest

    if sys.platform != 'win32':
        pytest.skip('Windows demo')
    from judgment_agent.models.credentials import protect, reveal

    raw = 'fixture-not-a-provider-key'
    blob = protect(raw)
    assert raw.encode() not in blob and reveal(blob) == raw
    with pytest.raises(ValueError):
        reveal(b'invalid')


def test_legacy_bootstrap_blocked():
    from unittest.mock import MagicMock

    import pytest
    from judgment_agent.core.db import create_schema

    db = MagicMock()
    db.engine.url.database = 'judgment'
    with pytest.raises(RuntimeError, match='旧版'):
        create_schema(db)
    db.engine.begin.assert_not_called()


def test_history_only():
    with TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 8000)) as c:
        assert '历史回放' in c.get('/').text
        assert c.get('/runs').status_code == 403
        c.headers['X-Pilot'] = 'v3'
        assert c.post('/runs/new').status_code == 405
        assert c.get('/runs/bad').status_code == 404
        assert c.get('/runs', headers={'origin': 'https://example.com'}).status_code == 403
