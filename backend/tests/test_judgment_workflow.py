import asyncio

import pytest


def test_preview_native_binding():
    from judgment_agent.workflows.judgment_workflow import assemble
    node = {'node_code': 'report', 'node_name': '报到', 'node_type': 'Step', 'position': 1,
            'slot': 'steps', 'parent_code': None, 'contract': {'inputs': ['topics'], 'output': 'reports'},
            'config': {'binding': {'source': 'analyst', 'module': 'task', 'stage': 'report'}}}
    snap = {'event': {'event_id': 'E', 'version': 'v1'}, 'nodes': [node]}
    projection = {}
    flow = assemble('preview', snap, None, {}, None, {}, None, None, None, projection=projection)
    assert projection['report']['type'] == type(flow.steps[0]).__name__ == 'Step'
    assert projection['report']['target'] == 'report'
    assert projection['report']['name'] == 'report'
    assert projection['report']['callback'] == 'report(data)'


@pytest.mark.parametrize('value, valid', [(False, True), (1, False), (None, False)])
def test_classification_evidence(value, valid):
    from judgment_agent.workflows.judgment_workflow import assemble
    node = dict(node_code='classify', node_name='判别', node_type='Step', parent_code=None,
                position=1, slot='steps', config={'binding': {'stage': 'event_judge'}},
                contract={'inputs': ['event'], 'output': 'classification'})
    snap = {'event': {'event_id': 'E', 'version': 'v1'}, 'nodes': [node]}
    live = {}

    async def invoke(*args):
        return {'relevant': value}

    async def fetch():
        return {'tonnes': 1}

    flow = assemble('test', snap, None, live, invoke, {}, None, None, fetch)
    run = flow.steps[0].executor(None)
    if valid:
        asyncio.run(run)
    else:
        with pytest.raises(ValueError, match='判别结果非法'):
            asyncio.run(run)
    trace = live['classify']
    assert trace['checks'][0]['passed'] is valid
    assert 'C51' not in trace['input']
    assert ('output' in trace) is valid


def test_debug_isolated():
    from judgment_agent.workflows.judgment_workflow import DebugForms
    snap = {'event': {'event_id': 'E'}, 'snapshot': {'split_limit': 3}}
    a, b = (DebugForms(k, snap) for k in ['one', 'two'])
    task = a.create_task(event_id='E', business_version='v1')
    assert a.submit_verified(unit_key='A:Q1', fields={'summary': 'x'}) == 'preview'
    assert not b.groups['analyst_results']
    assert a.read_form(task['task_id'], business_version='v1')['groups']['analyst_results']['A:Q1']['summary'] == 'x'
    assert 'analyst_results' not in snap


def test_card():
    from judgment_agent.workflows.judgment_workflow import validate_card
    card = {'summary': '供应', 'references': ['a:Q1']}
    assert validate_card(card, {'a:Q1': {'status': '已输出'}}) == card
    for results in [{}, {'a:Q1': {'status': '无贡献'}}]:
        with pytest.raises(ValueError):
            validate_card(card, results)


def test_conflict():
    from demo.business_service.public_api import merge_unit
    from fastapi import HTTPException
    row = {'analyst_results': {}, 'receipts': {}}
    receipt = {'receipt_id': 'k', 'unit_key': 'u', 'fields': {'summary': 'ok'}}
    merge_unit(row, receipt)
    merge_unit(row, receipt)
    assert len(row['receipts']) == 1
    with pytest.raises(HTTPException) as err:
        merge_unit(row, {**receipt, 'fields': {'summary': 'different'}})
    assert err.value.status_code == 409


def test_failed_branch():
    from judgment_agent.workflows.analyst_execution import parallel

    async def fail(item):
        raise ValueError('引用不合法')

    with pytest.raises(ValueError, match='market:Q1'):
        asyncio.run(parallel([{'unit_key': 'market:Q1'}], fail))
