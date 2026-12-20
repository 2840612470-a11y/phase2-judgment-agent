from datetime import UTC, datetime, timedelta

import pytest

from judgment_agent.core.config import QueueConfig
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.workflows.rules import RuleContext, RuleFailure, finalize_handoff


def test_reclaimed_job_rejects_old_owner(db):
    q = JobQueue(db, QueueConfig(lease_seconds=5))
    q.enqueue(run_id='r', node_id='classify', unit_key='u', payload={}, idempotency_key='k')
    now = datetime.now(UTC)
    old = q.claim(now)[0]
    new = q.claim(now + timedelta(seconds=6))[0]
    assert not q.complete(old.job_id, {}, lease=old.leased_until)
    assert not q.fail(old.job_id, {}, lease=old.leased_until)
    assert q.complete(new.job_id, {'ok': True}, lease=new.leased_until)
    assert not q.fail(new.job_id, {}, lease=new.leased_until)


@pytest.mark.parametrize('outputs', [{}, {'check_card': {'decision': 'revise'}},
    {'check_card': {'decision': 'pass'}, 'recheck_card': {'decision': 'revise'}}])
def test_handoff_requires_latest_approval(outputs):
    ctx = RuleContext('r', 'tenant', 'event', 'dry-run', 'zh', {}, outputs)
    with pytest.raises(RuleFailure):
        finalize_handoff(ctx, {})


def test_worker_input_only_includes_direct_completed_parents():
    from judgment_agent.runtime.worker import upstream_inputs
    graph = {'edges': [{'from': key, 'to': 'judge'} for key in ('a', 'b', 'skipped')]}
    assert upstream_inputs(graph, 'judge', {'a': 1, 'b': 2, 'other': 3}) == {'a': 1, 'b': 2}
