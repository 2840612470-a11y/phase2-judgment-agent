import asyncio

import pytest
from agno.workflow import StepInput, StepOutput
from judgment_agent.workflows.native_rules import callbacks
from judgment_agent.workflows.rules import RuleContext, RuleFailure


@pytest.mark.parametrize(('related', 'judge', 'score', 'expected'), [
    (True, True, 95, 'approved'), (True, True, 79, 'paused'),
    (True, False, 95, 'rejected'), (False, True, 95, 'unrelated')])
def test_native_branch(related, judge, score, expected):
    from agno.db.in_memory import InMemoryDb
    from agno.workflow import Condition, Router, Step, Workflow
    from judgment_agent.workflows.native_rules import bind_review

    fn = bindings()
    calls = []

    def classify(step_input):
        return StepOutput(content={'related': related, 'confidence': 95})

    def initial(step_input):
        return StepOutput(content={'related': judge, 'confidence': score})

    def after(step_input):
        calls.append('after')
        return StepOutput(content=step_input.get_step_output('human_confirm').content)

    def step(name, executor):
        return Step(name=name, executor=executor, max_retries=0)

    route = Router(name='release_route', selector=fn['select_release'], choices=[
        step('approved', fn['record_decision']), step('needs_human', fn['record_decision']),
        step('rejected', fn['stop_rejected'])])
    wf = Workflow(name='branch', db=InMemoryDb(), telemetry=False, steps=[
        step('classify', classify), step('initial_judge', initial),
        Condition(name='relevance', evaluator=fn['is_related'],
                  steps=[step('release_gate', fn['release_decision']), route],
                  else_steps=[step('end_unrelated', fn['end_unrelated'])]),
        step('human_confirm', fn['review_gate']), step('after', after)])
    bind_review(wf, {'human_confirm': {'review_when': 'needs_human', 'require_approved': True,
                                        'on_reject': 'cancel', 'on_timeout': 'cancel'}})
    result = asyncio.run(wf.arun('sample', stream=False))
    assert calls == (['after'] if expected == 'approved' else [])
    if expected == 'paused':
        assert result.status.value.lower() == 'paused'
    else:
        assert result.status.value.lower() == 'completed'
        assert expected in str(result.content)


def bindings():
    ctx = RuleContext('r', 'demo', 'e', 'dry-run', 'zh', {})
    return {f.__name__: f for f in callbacks(ctx, {'release_gate': {'threshold': 80}})}


def inputs(**values):
    return StepInput(previous_step_outputs={k: StepOutput(content=v) for k, v in values.items()})


@pytest.mark.parametrize(('related', 'score', 'expected'), [
    (True, 80, 'approved'), (True, 79, 'needs_human'), (False, 95, 'rejected')])
def test_release(related, score, expected):
    fn = bindings()
    value = fn['release_decision'](inputs(initial_judge={'related': related, 'confidence': score}))
    assert value.content == {'decision': expected}
    assert fn['is_related'](inputs(classify={'related': related, 'confidence': score})) is related


def test_closed_gate():
    fn = bindings()
    with pytest.raises(RuleFailure):
        fn['select_release'](inputs(release_gate={'decision': 'other'}), [])
    with pytest.raises(RuleFailure):
        fn['ensure_task'](inputs(human_confirm={'decision': 'needs_human'}))
    with pytest.raises(RuleFailure):
        fn['finalize_handoff'](inputs(check_card={'decision': 'revise'}))
    with pytest.raises(RuleFailure):
        fn['finalize_handoff'](inputs(check_card={'decision': 'pass'}))
    data = inputs(check_card={'decision': 'pass'}, cross_review={'summary': 'test'})
    assert fn['finalize_handoff'](data).content['published'] is False
