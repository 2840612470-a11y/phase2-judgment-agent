import pytest
from judgment_agent.runtime.native_jobs import checked, verify


def test_output_contract():
    with pytest.raises(ValueError):
        checked('classify', {'related': True, 'confidence': 101, 'reason': 'test'})
    with pytest.raises(ValueError):
        checked('initial_judge', {'related': True, 'confidence': 90, 'reason': 'test', 'admin': True})
    with pytest.raises(ValueError):
        checked('graph_path', {'path': []})


def test_independent_read():
    receipt = {'node': 'classify', 'unit': 'classify', 'seq': 2, 'columns': ['classification'],
               'after': {'classification': {'related': True}}}
    event = {'event_id': 'EVT-CORN-001', 'version': 'v1'}
    row = {**event, 'run_id': 'run-123', 'tenant_id': 'demo', 'changes': [receipt], **receipt['after']}
    verify(row, 'run-123', event, 'classify', receipt['after'], receipt)
    for bad in [{'version': 'v2'}, {'changes': []}, {'run_id': 'other'}, {'classification': {'related': 1}}]:
        with pytest.raises(ValueError):
            verify({**row, **bad}, 'run-123', event, 'classify', receipt['after'], receipt)
