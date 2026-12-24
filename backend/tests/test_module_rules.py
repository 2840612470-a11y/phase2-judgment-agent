from unittest.mock import Mock

import pytest

from judgment_agent.tools.module_rules import resolve_rules


REQUEST = dict(request_id='c7611523-a4d6-416c-9e71-f5a77bab0692', event_id='sample',
               business_version='v1', flow_code='event-library')
KEY = ('event_library', 'event_judge')


@pytest.fixture
def fetch():
    return Mock(return_value=dict(tenant_id='demo', snapshot_id='s1', category_id='corn',
        event_id='sample', business_version='v1', modules=[dict(module=KEY[0], version='r1',
        execution_policy={'max_model_calls': 4}, stages=[dict(stage=KEY[1], model_ref='m',
        execution_policy={'max_tool_calls': 0})])]))


def resolve(fetch, keys=(KEY, KEY)):
    from demo.business_service.preview_scope import PREVIEW_SCOPE
    return resolve_rules(fetch, REQUEST, tenant='demo', category='corn', keys=keys, authorized=PREVIEW_SCOPE)


def test_external_scope_and_budget(fetch):
    key = ('other_module', 'renamed')
    group = fetch.return_value['modules'][0]
    group.update(module=key[0], execution_policy={'max_retries': 0})
    group['stages'] = [dict(stage=key[1], agent_ref={'id':'opaque','version':4})]
    args = dict(tenant='demo', category='corn', keys=[key])
    with pytest.raises(ValueError):
        resolve_rules(fetch, REQUEST, **args, authorized={})
    fetch.assert_not_called()
    rules = resolve_rules(fetch, REQUEST, **args, authorized={key:'module_rule'})
    assert rules[key].policy.max_retries == 0
    group['stages'][0]['resources'] = []
    with pytest.raises(ValueError):
        resolve_rules(fetch, REQUEST, **args, authorized={key:'module_rule'})


def test_one_batch_and_policy_origin(fetch):
    result = resolve(fetch)
    fetch.assert_called_once_with({**REQUEST, 'scopes': [{'module': KEY[0], 'stages': [KEY[1]]}]})
    rule = result[KEY]
    assert rule.policy.max_model_calls == 4 and rule.policy.max_tool_calls == 0
    assert rule.policy.max_retries == 2 and rule.policy.max_steps == 30
    assert dict(rule.origins)['max_tool_calls'] == 'stage'
    assert dict(rule.origins)['max_model_calls'] == 'module'
    fetch.return_value['modules'][0]['execution_policy'].clear()
    assert rule.policy.max_model_calls == 4


@pytest.mark.parametrize('invalid', [True, -1, None, 1.5, '2'])
def test_reject_bad_limit(fetch, invalid):
    fetch.return_value['modules'][0]['stages'][0]['execution_policy']['max_tool_calls'] = invalid
    with pytest.raises(ValueError):
        resolve(fetch)


@pytest.mark.parametrize('field', ['tenant_id', 'category_id', 'event_id', 'business_version'])
def test_identity(fetch, field):
    fetch.return_value[field] = 'other'
    with pytest.raises(ValueError):
        resolve(fetch)


def test_reject_duplicate_and_partial(fetch):
    with pytest.raises(ValueError):
        resolve(fetch, [KEY, ('event_library', 'graph_path')])
    rows = fetch.return_value['modules'][0]['stages']
    rows.append(rows[0])
    with pytest.raises(ValueError):
        resolve(fetch)


def test_full_chain_is_one_request(fetch):
    keys = [KEY, ('judgment_task', 'split_topics'), ('cross_judgment', 'check_card')]
    for module, stage in keys[1:]:
        fetch.return_value['modules'].append(dict(module=module, version='r2',
            execution_policy={'max_model_calls': 5, 'max_retries': 0},
            stages=[dict(stage=stage, model_ref='m', execution_policy={'max_model_calls': 1})]))
    rules = resolve(fetch, keys)
    assert fetch.call_count == 1 and len(fetch.call_args.args[0]['scopes']) == 3
    for key in keys[1:]:
        assert rules[key].policy.max_model_calls == 1 and rules[key].policy.max_retries == 0
