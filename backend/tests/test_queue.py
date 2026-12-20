from datetime import UTC, datetime, timedelta

from judgment_agent.core.config import QueueConfig
from judgment_agent.runtime.queue import JobQueue, make_idempotency_key


def _enqueue(queue, unit="u1", key=None):
    return queue.enqueue(run_id="run-1", node_id="analyst_units", unit_key=unit,
                         payload={"topic_no": 1}, idempotency_key=key or f"idem-{unit}",
                         agent_code="data_analyst", topic_no=1, analyst_id="data_1",
                         task_version="v1")


def test_enqueue_dedupes_by_run_and_unit(db):
    q = JobQueue(db, QueueConfig())
    assert _enqueue(q) is True
    assert _enqueue(q) is False  # 同 (run_id, unit_key) 不重复入队


def test_claim_respects_concurrency_cap_and_lease_reclaim(db):
    cfg = QueueConfig(max_concurrent_units=4, lease_seconds=30, max_attempts=3)
    q = JobQueue(db, cfg)
    for i in range(6):
        _enqueue(q, unit=f"u{i}")
    now = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    first = q.claim(now=now)
    assert len(first) == 4 and q.active_count(now=now) == 4
    assert q.claim(now=now) == []
    later = now + timedelta(seconds=31)
    reclaimed = q.claim(now=later)
    assert len(reclaimed) == 4 and all(job.attempts == 2 for job in reclaimed)


def test_complete_idempotent_and_fail_after_max_attempts(db):
    q = JobQueue(db, QueueConfig(max_attempts=2, lease_seconds=1))
    _enqueue(q, unit="u1")
    now = datetime(2026, 12, 20, tzinfo=UTC)
    job = q.claim(now=now)[0]
    assert q.complete(job.job_id, {"ok": True}) is True
    assert q.complete(job.job_id, {"ok": True}) is False
    _enqueue(q, unit="u2")
    j2 = q.claim(now=now)[0]
    q.fail(j2.job_id, {"error": "timeout"})
    j3 = q.claim(now=now + timedelta(seconds=2))[0]
    q.fail(j3.job_id, {"error": "timeout"})
    assert q.claim(now=now + timedelta(seconds=10)) == []


def test_idempotency_key_stable():
    k1 = make_idempotency_key("demo", "v1", "v1:1:data_1")
    k2 = make_idempotency_key("demo", "v1", "v1:1:data_1")
    assert k1 == k2 and len(k1) == 64
