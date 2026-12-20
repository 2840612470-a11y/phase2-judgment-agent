from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from judgment_agent.core.db import Db
from judgment_agent.core.tables import dry_draft
from judgment_agent.validators.mapping import check_write_fields


class WriteSink(Protocol):
    def read_event(self, event_id: str) -> dict: ...
    def read_baseline(self, *, task_id: str, event_id: str, business_version: str) -> dict: ...
    def create_task(self, *, event_id: str, business_version: str) -> dict: ...
    def write_analysis(self, *, task_id: str, business_version: str, unit_key: str,
                       fields: dict, idempotency_key: str) -> dict: ...
    def read_form(self, task_id: str, *, business_version: str) -> dict: ...
    def verify_write(self, *, task_id: str, business_version: str, unit_key: str,
                     expected_fields: dict) -> bool: ...


class DryRunSink:
    def __init__(self, inner: Any, db: Db, *, tenant_id: str, run_id: str):
        self._inner = inner
        self._db = db
        self._tenant_id = tenant_id
        self._run_id = run_id

    def _put(self, session, draft_key: str, payload: dict) -> None:
        session.execute(pg_insert(dry_draft).values(
            tenant_id=self._tenant_id, run_id=self._run_id, draft_key=draft_key, payload=payload,
        ).on_conflict_do_update(index_elements=["tenant_id", "run_id", "draft_key"],
                                set_={"payload": payload}))

    def _drafts(self, session) -> dict[str, dict]:
        rows = session.execute(select(dry_draft).where(
            dry_draft.c.tenant_id == self._tenant_id,
            dry_draft.c.run_id == self._run_id)).mappings().all()
        return {row["draft_key"]: row["payload"] for row in rows}

    def http_get(self, path: str) -> dict:
        return self._inner.http_get(path)

    def read_event(self, event_id: str) -> dict:
        return self._inner.read_event(event_id)

    def read_baseline(self, *, task_id: str, event_id: str, business_version: str) -> dict:
        return self._inner.read_baseline(task_id="", event_id=event_id,
                                         business_version=business_version)

    def create_task(self, *, event_id: str, business_version: str) -> dict:
        draft_task = f"dry-{self._run_id}-{event_id}"
        with self._db.session_factory() as session:
            self._put(session, f"task:{event_id}:{business_version}",
                      {"task_id": draft_task, "business_version": business_version})
            session.commit()
        return {"task_id": draft_task, "business_version": business_version, "persisted": False}

    def write_analysis(self, *, task_id: str, business_version: str, unit_key: str,
                       fields: dict, idempotency_key: str) -> dict:
        check_write_fields(fields)
        with self._db.session_factory() as session:
            self._put(session, f"unit:{unit_key}",
                      {"fields": fields, "idempotency_key": idempotency_key})
            session.commit()
        return {"receipt_id": f"dry-{idempotency_key}", "task_id": task_id,
                "unit_key": unit_key, "fields": fields, "persisted": False}

    def read_form(self, task_id: str, *, business_version: str) -> dict:
        with self._db.session_factory() as session:
            drafts = self._drafts(session)
        results = {key.removeprefix("unit:"): value["fields"]
                   for key, value in drafts.items() if key.startswith("unit:")}
        groups = {"event": {}, "snapshot": {}, "task": {"task_id": task_id, "persisted": False},
                  "topics": {}, "analyst_plan": {}, "analyst_results": results,
                  "dispatch_log": [], "evaluation": []}
        return {"task_id": task_id, "business_version": business_version, "groups": groups,
                "persisted": False}

    def verify_write(self, *, task_id: str, business_version: str, unit_key: str,
                     expected_fields: dict) -> bool:
        form = self.read_form(task_id, business_version=business_version)
        return form["groups"]["analyst_results"].get(unit_key) == expected_fields
