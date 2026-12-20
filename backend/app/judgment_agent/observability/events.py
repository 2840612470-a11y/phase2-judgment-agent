from sqlalchemy import insert
from sqlalchemy.orm import Session

from judgment_agent.core.tables import run_event
from judgment_agent.observability.redact import redact


def emit_event(
    session: Session, *, run_id: str, kind: str, node_id: str | None = None,
    unit_key: str | None = None, payload: dict | None = None, level: str = "info",
    grant_provider=None,
) -> None:
    session.execute(insert(run_event).values(
        run_id=run_id, node_id=node_id, unit_key=unit_key, kind=kind, level=level,
        payload=redact(payload or {}),
    ))
