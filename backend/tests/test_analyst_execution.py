import asyncio

import pytest
from judgment_agent.workflows.analyst_execution import freeze_plan, rounds


def test_missing_plugin_is_not_failure():
    plan = freeze_plan({'a': {'claims': [{'topic': 'Q1', 'data': ['C51']}], 'reason': ''}},
                       {'Q1'}, {'a': False}, {'C51'})
    assert not plan['units'] and plan['skipped'][0]['status'] == '未安排'


def test_v4_tree():
    from judgment_agent.core.public_config import ordered

    with pytest.raises(ValueError):
        ordered([{'node_code': 'x', 'parent_code': 'x', 'position': 1, 'slot': 'steps'}])


def test_plan_rejects_unknown_and_duplicate():
    for ids in [['Q4'], ['Q1', 'Q1'], []]:
        with pytest.raises(ValueError):
            freeze_plan({'a': {'claims': [{'topic': x, 'data': []} for x in ids], 'reason': ''}}, {'Q1'}, {'a': False}, set())


@pytest.mark.asyncio
async def test_two_rounds():
    roles = {'policy': ['Q1'], 'market': ['Q1','Q2'], 'data': ['Q2','Q3'], 'tech': []}
    active = peak = 0
    calls = []

    async def invoke(stage, role, payload):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        calls.append((stage, role))
        if stage == 'report':
            return {'claims': [{'topic': x, 'data': []} for x in roles[role]], 'reason': '本次事件没有涉及技术变化，无法提供独立技术判断。'}
        return {'status': '已输出', 'summary': '证据不足以量化幅度', 'references': ['event']}

    result = await rounds(dict.fromkeys(roles, False), {'Q1':'一','Q2':'二','Q3':'三'}, [], invoke)
    assert peak == 4 and len(calls) == 9
    assert [s for s, _ in calls] == ['report']*4 + ['analysis']*5
    assert len(result['reports']) == 4 and len(result['results']) == 5
    assert 'market:Q1' in result['results']
