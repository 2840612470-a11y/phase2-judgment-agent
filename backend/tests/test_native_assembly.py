import asyncio

import pytest
from agno.registry import Registry
from agno.workflow import Parallel, StepOutput
from judgment_agent.core.flow_graph import FlowGraphError, native_tree
from judgment_agent.core.seed import publish_native
from judgment_agent.core.snapshot import load_native, snapshot_digest
from judgment_agent.core.tables import orchestration_node
from judgment_agent.workflows.assembly import assemble_native

KEY = {'tenant_id': 'test', 'flow_code': 'sample', 'version': 1}
REFS = {'executor_ref': {'left', 'right'}, 'selector': {'choose'}, 'evaluator': {'allow'},
        'end_condition': {'stop'}}


def node(code, kind='Step', parent=None, pos=1, slot='steps', **config):
    return {'node_code': code, 'node_type': kind, 'parent_code': parent, 'position': pos,
            'slot': slot, 'config': config, 'contract': {}}


def rows():
    return [node('second', parent='both', pos=2, executor_ref='right'),
            node('first', parent='both', executor_ref='left'), node('both', 'Parallel', 'group'),
            node('group', 'Steps', 'gate'), node('gate', 'Condition', evaluator='allow'),
            node('fallback', parent='gate', slot='else_steps', executor_ref='left'),
            node('route', 'Router', pos=2, selector='choose'),
            node('repeat', 'Loop', 'route', slot='choices', max_iterations=2, end_condition='stop'),
            node('finish', parent='repeat', executor_ref='right')]


@pytest.mark.parametrize('change', [
    {'position': 1}, {'position': True}, {'parent_code': 'missing'}, {'slot': 'choices'},
    {'node_type': 'Agent'}, {'config': {'executor_ref': 'unknown'}}, {'version': 2},
    {'config': {'executor_ref': 'left', 'timeout': 1}}, {'config': {'executor_ref': 'left', 'agent_id': 'a'}},
    {'contract': []}, {'tenant_id': 'other'}, {'node_code': 'first'}, {'handler_key': 'legacy'},
])
def test_reject(change):
    data = rows()
    data[0].update(change)
    with pytest.raises(FlowGraphError):
        native_tree(KEY, data, REFS)


def test_cycles_and_limits():
    for bad in [[], [node('a', 'Steps', 'b'), node('b', 'Steps', 'a'), node('ok', executor_ref='left')],
                [node('empty', 'Parallel')], [node('l', 'Loop'), node('a', parent='l', executor_ref='left')]]:
        with pytest.raises(FlowGraphError):
            native_tree(KEY, bad, REFS)


def test_db_to_agno(db):
    with db.session_factory.begin() as session:
        publish_native(session, KEY, rows(), REFS)
        publish_native(session, KEY, list(reversed(rows())), REFS)
    with db.session_factory.begin() as session:
        frozen = load_native(session, KEY, REFS)
        session.execute(orchestration_node.update().values(remark='人工备注'))
        assert load_native(session, KEY, REFS) == frozen
        session.execute(orchestration_node.update().where(orchestration_node.c.node_code == 'first').values(
            config={'executor_ref': 'right'}))
        with pytest.raises(FlowGraphError, match='摘要'):
            load_native(session, KEY, REFS)
    calls = []
    started = asyncio.Event()

    async def left(step_input):
        calls.append('left')
        await asyncio.wait_for(started.wait(), 2)
        return StepOutput(content='left')

    async def right(step_input):
        calls.append('right')
        started.set()
        return StepOutput(content='right')

    def allow(step_input):
        return True

    def choose(step_input, step_choices):
        return step_choices[0]

    def stop(outputs):
        return True

    registry = Registry(functions=[left, right, allow, choose, stop])
    workflow = assemble_native(frozen, snapshot_digest(frozen), KEY, registry)
    assert not calls
    parallel = workflow.steps[0].steps[0].steps[0]
    assert isinstance(parallel, Parallel)
    assert [s.step_id for s in parallel.steps] == ['first', 'second']
    result = asyncio.run(workflow.arun('test', stream=False))
    assert result.status.value.upper() == 'COMPLETED', result.content
    assert sorted(calls) == ['left', 'right', 'right']
