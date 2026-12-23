import pytest
from judgment_agent.models.credentials import model_pin
from judgment_agent.runtime.trial_runtime import questions


def test_failed_replay():
    from judgment_agent.runtime.trial_runtime import replay

    job = {'status': 'failed', 'error': '无可执行认领，禁止汇合'}
    steps = [{'step_name': 'split_topics', 'content': {'Q1': '原因'}},
             {'step_name': 'report', 'content': {'reports': {'market': {'claims': []}},
              'plan': {'units': [], 'skipped': []}}}]
    view = replay(job, steps, {})
    assert view['steps']['report']['reports']['market']['claims'] == []
    assert '无人认领' in view['error']
    steps[1]['content']['plan']['skipped'].append({'reason': '未授权取数插件'})
    assert '未授权取数插件' in replay(job, steps, {})['error']
    assert replay(job, steps[:1], {})['error'] == job['error']
    assert 'secret' not in str(replay({**job, 'error': 'secret'}, [], {}))


def test_gate():
    row = {'enabled': True, 'connection_status': 'PASS', 'mr': 2, 'kr': 1, 'params': {}, 'api_key_encrypted': b'private'}
    assert 'private' not in str(model_pin(row))
    for bad in [None, {**row, 'enabled': False}, {**row, 'connection_status': 'FAIL'}, {**row, 'params': {'base_url': 'x'}}]:
        with pytest.raises(ValueError):
            model_pin(bad)


def test_topic_limits():
    assert questions({'topics': ['甲','乙']}, 3) == {'Q1':'甲','Q2':'乙'}
    for bad in [[], ['甲','甲'], [''], ['甲','乙','丙','丁']]:
        with pytest.raises(ValueError):
            questions({'topics': bad}, 3)
