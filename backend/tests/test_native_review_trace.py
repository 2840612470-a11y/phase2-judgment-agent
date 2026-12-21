import asyncio

import pytest
from agno.workflow import Condition, Loop, Step, StepOutput, Steps, Workflow
from judgment_agent.workflows.native_rules import callbacks
from judgment_agent.workflows.rules import RuleContext


@pytest.mark.parametrize(('initial', 'second', 'ready'), [('pass', None, True), ('revise', 'pass', True),
                                                         ('revise', 'revise', False)])
def test_review(initial, second, ready):
    fn = {f.__name__: f for f in callbacks(RuleContext('r', 'demo', 'e', 'dry-run', 'zh', {}), {})}
    calls = []

    def action(name, value):
        def execute(step_input):
            calls.append(name)
            return StepOutput(content=value)
        return Step(name=name, executor=execute, max_retries=0)

    revision = Steps(name='revision_steps', steps=[action('revise_card', {'summary': 'new'}),
                                                    action('recheck_card', {'decision': second})])
    loop = Loop(name='revise_once', steps=[revision], max_iterations=1, end_condition=fn['revision_finished'])
    wf = Workflow(name='review', telemetry=False, steps=[
        action('cross_review', {'summary': 'original'}), action('check_card', {'decision': initial}),
        Condition(name='revision_gate', evaluator=fn['needs_revision'], steps=[loop]),
        Step(name='finalize_handoff', executor=fn['finalize_handoff'], max_retries=0)])
    from judgment_agent.workflows.native_rules import bind_review
    bind_review(wf, {})
    from judgment_agent.workflows.rules import RuleFailure
    if not ready:
        with pytest.raises(RuleFailure, match='最新核对结果未通过'):
            asyncio.run(wf.arun('test', stream=False))
        assert calls == ['cross_review', 'check_card', 'revise_card', 'recheck_card']
        return
    result = asyncio.run(wf.arun('test', stream=False))
    assert calls == ['cross_review', 'check_card'] + (['revise_card', 'recheck_card'] if second else [])
    assert result.content['published'] is False
    assert result.content['handoff_status'] == 'READY_FOR_REPORT'
    assert result.content['judgment']['summary'] == ('new' if second else 'original')


def test_view():
    from judgment_agent.runtime.native_view import run_view
    data = {'steps': [{'type': 'Parallel', 'name': 'prepare', 'steps': [
        {'type': 'Step', 'name': 'child', 'agent_id': 'role'}]}], 'contracts': {}, 'agents': {
            'role': {'instructions': 'test prompt', 'version': 2, 'model': {'code': 'm', 'provider': 'p',
                     'version': 1, 'model_id': 'm', 'credential_ref': 'private'}}}}
    run = {'step_results': [{'step_name': 'prepare', 'steps': [{'step_name': 'child', 'step_run_id': 'r'}]}],
           'step_executor_runs': [{'run_id': 'r', 'input': {'input_content': 'actual'}, 'content': 'answer',
                                   'reasoning_content': 'private', 'tools': [{'tool_name': 'lookup',
                                   'tool_args': {'api_key': 'private'}}]}]}
    view = run_view(data, run)
    assert 'private' not in str(view)
    assert view['nodes'][1]['depth'] == 1
    assert view['nodes'][1]['input'] == 'actual'
    assert view['nodes'][1]['output'] == 'answer'
    assert view['nodes'][1]['tools'][0]['tool_name'] == 'lookup'
    assert run_view(data, {})['nodes'][1]['input'] is None
