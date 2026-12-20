import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from judgment_agent.core.config import QueueConfig
from judgment_agent.core.db import Db


@dataclass(frozen=True)
class Job:
    job_id: str
    run_id: str
    node_id: str
    unit_key: str
    payload: dict
    attempts: int
    max_attempts: int
    idempotency_key: str
    agent_code: str | None = None
    topic_no: int | None = None
    analyst_id: str | None = None
    task_version: str | None = None
    leased_until: datetime | None = None


def make_idempotency_key(tenant_id: str, task_version: str, unit_key: str,
                         operation: str = "WRITE_ANALYSIS", *, event_id: str = "",
                         task_id: str = "", node_id: str = "") -> str:
    raw = json.dumps([tenant_id, event_id, task_id, task_version, node_id, unit_key, operation],
                     separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _utc(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


class JobQueue:
    def __init__(self, db: Db, config: QueueConfig):
        self._db = db
        self._config = config

    def enqueue(self, *, run_id: str, node_id: str, unit_key: str, payload: dict,
                idempotency_key: str, max_attempts: int | None = None,
                agent_code: str | None = None, topic_no: int | None = None,
                analyst_id: str | None = None, task_version: str | None = None) -> bool:
        with self._db.engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO phase2.flow_job (job_id, run_id, node_id, unit_key, payload,
                    idempotency_key, max_attempts, agent_code, topic_no, analyst_id, task_version)
                VALUES (:job_id, :run_id, :node_id, :unit_key, CAST(:payload AS jsonb),
                    :idempotency_key, :max_attempts, :agent_code, :topic_no, :analyst_id,
                    :task_version)
                ON CONFLICT (run_id, unit_key) DO NOTHING
            """), {
                "job_id": uuid.uuid4().hex, "run_id": run_id, "node_id": node_id,
                "unit_key": unit_key, "payload": json.dumps(payload, ensure_ascii=False),
                "idempotency_key": idempotency_key,
                "max_attempts": max_attempts or self._config.max_attempts,
                "agent_code": agent_code, "topic_no": topic_no, "analyst_id": analyst_id,
                "task_version": task_version,
            })
            return result.rowcount == 1

    def active_count(self, now: datetime | None = None) -> int:
        moment = _utc(now)
        with self._db.engine.connect() as conn:
            return conn.execute(text(
                "SELECT count(*) FROM phase2.flow_job "
                "WHERE status='running' AND leased_until > :now"), {"now": moment}).scalar_one()

    def claim(self, now: datetime | None = None, *, run_id: str | None = None) -> list[Job]:
        moment = _utc(now)
        with self._db.engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('jf-queue'))"))
            conn.execute(text("""
                UPDATE phase2.flow_job SET status='failed', error=CAST(:err AS jsonb),
                    updated_at=:now
                WHERE (CAST(:scope AS text) IS NULL OR run_id=:scope)
                  AND status='running' AND leased_until <= :now AND attempts >= max_attempts
            """), {"now": moment, "scope": run_id, "err": json.dumps({"error": "lease_expired"})})
            conn.execute(text("""
                UPDATE phase2.flow_job SET status='queued', leased_until=NULL, updated_at=:now
                WHERE (CAST(:scope AS text) IS NULL OR run_id=:scope)
                  AND status='running' AND leased_until <= :now AND attempts < max_attempts
            """), {"now": moment, "scope": run_id})
            active = conn.execute(text(
                "SELECT count(*) FROM phase2.flow_job "
                "WHERE status='running' AND leased_until > :now"), {"now": moment}).scalar_one()
            slots = self._config.max_concurrent_units - int(active)
            if slots <= 0:
                return []
            rows = conn.execute(text("""
                SELECT job_id, run_id, node_id, unit_key, payload, attempts, max_attempts,
                       idempotency_key, agent_code, topic_no, analyst_id, task_version
                FROM phase2.flow_job WHERE status='queued'
                  AND (CAST(:scope AS text) IS NULL OR run_id=:scope)
                ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT :slots
            """), {"slots": slots, "scope": run_id}).mappings().all()
            until = moment + timedelta(seconds=self._config.lease_seconds)
            for row in rows:
                conn.execute(text("""
                    UPDATE phase2.flow_job SET status='running', attempts=attempts+1,
                        leased_until=:until, updated_at=:now WHERE job_id=:job_id
                """), {"until": until, "now": moment, "job_id": row["job_id"]})
            jobs = []
            for row in rows:
                data = dict(row)
                data["attempts"] = int(row["attempts"]) + 1
                jobs.append(Job(**data, leased_until=until))
            return jobs

    def complete(self, job_id: str, result: dict, *, lease: datetime | None = None) -> bool:
        with self._db.engine.begin() as conn:
            res = conn.execute(text("""
                UPDATE phase2.flow_job SET status='done', error=NULL, result=CAST(:result AS jsonb),
                    leased_until=NULL, updated_at=now()
                WHERE job_id=:job_id AND status='running'
                  AND (CAST(:lease AS timestamptz) IS NULL OR leased_until=:lease)
            """), {"job_id": job_id, "lease": lease, "result": json.dumps(result, ensure_ascii=False)})
            return res.rowcount == 1

    def fail(self, job_id: str, error: dict, *, lease: datetime | None = None) -> bool:
        with self._db.engine.begin() as conn:
            res = conn.execute(text("""
                UPDATE phase2.flow_job SET
                    status=CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                    error=CAST(:error AS jsonb), leased_until=NULL, updated_at=now()
                WHERE job_id=:job_id AND status='running'
                  AND (CAST(:lease AS timestamptz) IS NULL OR leased_until=:lease)
            """), {"lease": lease, "error": json.dumps(error, ensure_ascii=False), "job_id": job_id})
            return res.rowcount == 1
