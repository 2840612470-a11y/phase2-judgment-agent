from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import BaseModel, ConfigDict
from test_resource_bindings import DB

from judgment_agent.runtime.workflow_admission import freeze_workflow
from judgment_agent.workflows.event_contract import validate_tree


def node(key, pos, inputs=(), parent=None, kind='Step', slot='steps'):
    binding = dict(source='module_rule', module='m', stage='s')
    row = dict(node_code=key, node_name=key, node_type=kind, parent_code=parent,
               position=pos, slot=slot, config={}, contract={'inputs':list(inputs)})
    if kind not in ('Parallel', 'Steps'):
        row['config']['binding'] = binding
        row['contract']['output'] = key
    return row


def test_execution_order_and_branch_coverage():
    with pytest.raises(ValueError):
        validate_tree([node('a', 1, ['b?']), node('b', 2)])
    rows = [node('p', 1, kind='Parallel'), node('a', 1, parent='p'),
            node('b', 2, ['a'], 'p'), node('end', 2, ['a'])]
    with pytest.raises(ValueError):
        validate_tree(rows)
    rows[2]['contract']['inputs'] = []
    validate_tree(rows)
    rows[0]['node_type'] = 'Condition'
    rows[0]['config'] = rows[1]['config']
    with pytest.raises(ValueError):
        validate_tree(rows)
    rows[-1]['contract']['inputs'] = ['a?']
    validate_tree(rows)
    rows[2]['slot'] = 'else_steps'
    rows[2]['contract']['output'] = 'a'
    rows[-1]['contract']['inputs'] = ['a']
    validate_tree(rows)


def test_only_continuing_routes_need_to_supply_required_input():
    rows = [node('route', 1, kind='Router'), node('yes', 1, parent='route', slot='choices'),
            node('no', 2, parent='route', slot='choices'), node('next', 2, ['yes'])]
    with pytest.raises(ValueError):
        validate_tree(rows)
    rows[2]['config'] = dict(binding=dict(source='function', module='m', stage='s'), stop=True)
    validate_tree(rows)
    rows[-1]['contract']['inputs'] = ['no']
    with pytest.raises(ValueError):
        validate_tree(rows)


class Reply(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ok: bool


@pytest.fixture
def admission():
    request = dict(request_id='r', flow_code='flow', version=3, event_id='e', business_version='b')
    stage = dict(stage='s', agent_ref={'id':'agent','version':4}, output_schema='reply',
                 execution_policy={'max_model_calls':2})
    fetch = Mock(return_value=dict(tenant_id='t', category_id='c', event_id='e', business_version='b',
        snapshot_id='snap', modules=[dict(module='m', version='v', stages=[stage])]))
    services = SimpleNamespace(tenant_id='t', binding_grants={('m','s'):'module_rule'},
        batch_rules=fetch, ceilings={}, schemas={'reply':Reply},
        grants=lambda *args:dict(tenant='t', category='c', module='m', permitted={'opaque'},
                                 allowed_agents={'agent'}, allowed_skills=set()),
        pin_model=lambda *args:dict(id='model', model_id='provider-name', revision=3, credential_revision=1))
    rows = [node('first', 1, ['request']), node('second', 2, ['first'])]
    return lambda:freeze_workflow(DB(), request, rows, 'c', services), services, stage, rows


def test_one_batch_and_exact_bindings(admission):
    freeze, services, _, _ = admission
    snap = freeze()
    services.batch_rules.assert_called_once()
    assert services.batch_rules.call_args.args[0]['scopes'] == [{'module':'m','stages':['s']}]
    for plan in snap['plans'].values():
        assert plan['resources']['agent']['version'] == 4
        assert plan['resources']['resources'][0]['version'] == 7
        assert plan['policy']['max_model_calls'] == 2
        assert plan['origins']['max_model_calls'] == 'stage'
        assert plan['snapshot_id'] == 'snap'


@pytest.mark.parametrize('failure', ['scope','contract','function','legacy'])
def test_reject_before_fetch(admission, failure):
    freeze, services, _, rows = admission
    if failure == 'scope':
        services.binding_grants.clear()
    elif failure == 'contract':
        rows[0]['contract']['inputs'] = ['second']
    elif failure == 'function':
        rows[0]['config']['binding'] = dict(source='function', stage='unknown')
    else:
        rows[0]['config']['sources'] = ['old']
    with pytest.raises(ValueError):
        freeze()
    services.batch_rules.assert_not_called()


@pytest.mark.parametrize('failure', ['model','override','schema','tools','tenant','credential'])
def test_reject_incomplete_plan(admission, failure):
    freeze, services, stage, _ = admission
    if failure == 'model':
        services.pin_model = lambda *args:dict(id='other', model_id='provider-name', revision=3, credential_revision=1)
    elif failure == 'override':
        stage['model_ref'] = 'other'
    elif failure == 'schema':
        services.schemas.clear()
    elif failure == 'tools':
        stage['required_tools'] = ['missing']
    elif failure == 'tenant':
        services.batch_rules.return_value['tenant_id'] = 'other'
    else:
        services.pin_model = lambda *args:dict(id='model', version=3, api_key='not-for-storage')
    with pytest.raises(ValueError):
        freeze()
