from datetime import UTC, datetime, timedelta

from judgment_agent.core.config import QueueConfig
from judgment_agent.runtime.queue import JobQueue


def _enqueue_many(q, count):
    for i in range(count):
        q.enqueue(run_id="run-load", node_id="analyst_units", unit_key=f"v1:1:a{i}",
                  payload={}, idempotency_key=f"idem-{i}", max_attempts=3)


def test_concurrency_cap_4_with_100_queued(db):
    q = JobQueue(db, QueueConfig(max_concurrent_units=4))
    _enqueue_many(q, 100)
    now = datetime(2026, 12, 20, tzinfo=UTC)
    claimed = q.claim(now=now)
    assert len(claimed) == 4
    assert q.claim(now=now) == []  # 已达上限
    done = 0
    for job in claimed:
        assert q.complete(job.job_id, {"ok": True})
        done += 1
    while done < 100:
        batch = q.claim(now=now)
        assert len(batch) <= 4
        assert q.active_count(now=now) <= 4
        for job in batch:
            assert q.complete(job.job_id, {"ok": True})
            done += 1
    assert done == 100 and q.active_count(now=now) == 0


def test_twelfth_unit_crash_after_commit_before_ack(db):
    q = JobQueue(db, QueueConfig(max_concurrent_units=4, lease_seconds=30))
    for i in range(12):
        q.enqueue(run_id="run-crash", node_id="analyst_units", unit_key=f"v1:1:a{i}",
                  payload={}, idempotency_key=f"idem-{i}", max_attempts=3)
    now = datetime(2026, 12, 20, tzinfo=UTC)
    processed = []
    twelveth = None
    while len(processed) < 11:
        for job in q.claim(now=now):
            if len(processed) < 11:
                q.complete(job.job_id, {"ok": True})
                processed.append(job.unit_key)
            else:
                twelveth = job  # 业务已提交，但未 ack（不调用 complete）
    assert len(set(processed)) == 11
    assert twelveth is not None
    assert q.claim(now=now) == []  # 第 12 个仍占着 running 租约
    later = now + timedelta(seconds=31)
    reclaimed = q.claim(now=later)
    assert [j.unit_key for j in reclaimed] == [twelveth.unit_key]
    assert reclaimed[0].attempts == 2
    assert q.complete(reclaimed[0].job_id, {"ok": True}) is True
    assert q.complete(reclaimed[0].job_id, {"ok": True}) is False  # 重复通知幂等
    assert q.active_count(now=later) == 0
