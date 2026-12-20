import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', [False, True])
async def test_local_trace(fault):
    from demo.local_trace import run
    rows = []
    result = await run(rows, fault)
    if fault:
        assert result['status'] == 'failed'
        assert rows[-1]['id'] == 'read_baseline'
        assert rows[-1]['status'] == 'failed'
        return
    assert result['status'] == 'READY_FOR_REPORT', result
    assert result['published'] is False
    assert len(result['groups']) == 8
    assert len(result['groups']['analyst_results']) == 4
    assert rows[-1]['id'] == 'finalize_handoff'
    assert all(r['status'] == 'done' for r in rows)
