import asyncio

import pytest
from agno.workflow import StepInput, StepOutput
from judgment_agent.workflows.native_dispatch import dispatch_plan
from judgment_agent.workflows.native_rules import callbacks
from judgment_agent.workflows.rules import RuleContext, RuleFailure


def inputs(**values):
    return StepInput(previous_step_outputs={k: StepOutput(content=v) for k, v in values.items()})


def plan():
    reports = [{'analyst_id': 'a', 'agent': 'data_analyst'}]
    ctx = RuleContext('r', 'demo', 'e', 'dry-run', 'zh', {'reports': reports})
    fn = {f.__name__: f for f in callbacks(ctx, {})}
    topics = {'topics': [{'topic_no': i} for i in range(1, 14)]}
    data = inputs(split_topics=topics, collect_reports=fn['collect_reports'](inputs()).content)
    return fn['build_assignment_plan'](data).content


def test_dispatch_callback_and_forms():
    from judgment_agent.workflows.native_dispatch import bind_dispatch
    from judgment_agent.workflows.rules import FORM_GROUPS

    results = {}
    frozen = plan()

    class Sink:
        def read_form(self, task_id, *, business_version):
            return {'groups': {**dict.fromkeys(FORM_GROUPS), 'analyst_results': results}}

    async def analyze(unit):
        results[unit['unit_key']] = {k: unit[k] for k in ('topic_no', 'analyst_id')}

    async def verified(unit):
        return unit['unit_key'] in results

    contract = {'batch_size': 4, 'candidate_versions': {'data_analyst': 2}}
    dispatch = bind_dispatch(contract, versions={'data_analyst': 2}, verified=verified, analyze=analyze)
    ctx = RuleContext('r', 'demo', 'e', 'dry-run', 'zh', {}, {'start': {'event': {'event_id': 'e'}}}, Sink())
    fn = {f.__name__: f for f in callbacks(ctx, {}, dispatch=dispatch)}
    data = inputs(plan_assignment=frozen, ensure_task={'task_id': 'dry-r'},
                  read_baseline={'baseline': {'split_limit': 13}},
                  split_topics={'topics': [u['topic'] for u in frozen['units']]})
    result = asyncio.run(fn['dispatch_units'](data))
    assert result.content['verified_units'] == 13
    form = fn['assemble_forms'](data).content
    assert len(form['form']) == 8 and form['units'] == 13
    results.pop(next(iter(results)))
    with pytest.raises(RuleFailure):
        fn['assemble_forms'](data)
    with pytest.raises(RuleFailure):
        bind_dispatch(contract, versions={'data_analyst': 1}, verified=verified, analyze=analyze)


def test_resume_from_receipts():
    frozen = plan()
    receipts = set()
    calls = []
    active = set()
    peaks = []
    interrupted = True

    async def verified(unit):
        if interrupted and len(receipts) == 12:
            raise ConnectionError('lost acknowledgement')
        return unit['unit_key'] in receipts

    async def analyze(unit):
        key = unit['unit_key']
        calls.append(key)
        active.add(key)
        peaks.append(len(active))
        await asyncio.sleep(0)
        receipts.add(key)
        active.remove(key)

    def run():
        return asyncio.run(dispatch_plan(frozen, batch_size=4, verified=verified, analyze=analyze))

    with pytest.raises(ConnectionError):
        run()
    assert len(receipts) == len(calls) == 12
    interrupted = False
    assert run().content['verified_units'] == 13
    assert len(receipts) == len(calls) == len(set(calls)) == 13
    assert max(peaks) == 4
    assert run().content['verified_units'] == 13
    assert len(calls) == 13


@pytest.mark.parametrize('state', [None, False])
def test_unverified_blocks_later_batches(state):
    calls = []

    async def verified(unit):
        return state

    async def analyze(unit):
        calls.append(unit['unit_key'])

    with pytest.raises(RuleFailure):
        asyncio.run(dispatch_plan(plan(), batch_size=4, verified=verified, analyze=analyze))
    assert len(calls) == (0 if state is None else 4)
