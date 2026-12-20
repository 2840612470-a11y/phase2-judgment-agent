from judgment_agent.core.tables import run_event
from judgment_agent.observability.events import emit_event
from judgment_agent.observability.redact import redact
from sqlalchemy import select


def test_redact_masks_secrets_and_truncates():
    payload = {
        "Authorization": "Bearer abcdef123456",
        "api_key": "sk-secret",
        "text": "x" * 100,
        "nested": {"token": "t0k", "ok": "fine"},
        "items": ["y" * 60],
    }
    out = redact(payload)
    assert out["Authorization"] == "[REDACTED]" and out["api_key"] == "[REDACTED]"
    assert out["text"] == "x" * 32 + "…(len=100)"
    assert out["nested"]["token"] == "[REDACTED]" and out["nested"]["ok"] == "fine"
    assert out["items"][0].endswith("…(len=60)")


def test_emit_event_persists_redacted_payload(db):
    with db.session_factory() as session:
        emit_event(session, run_id="run-1", node_id="classify", kind="model_call",
                   payload={"Authorization": "Bearer zzz", "model": "offline-mock"})
        session.commit()
        row = session.execute(
            select(run_event).where(run_event.c.run_id == "run-1")).mappings().one()
    assert row["payload"]["Authorization"] == "[REDACTED]"
    assert row["payload"]["model"] == "offline-mock"
