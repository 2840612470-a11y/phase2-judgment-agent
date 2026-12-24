import pytest
from fastapi import HTTPException
from judgment_agent.runtime.flow_console import validate, check_base


def test_real_admission_blockers_are_independent():
    from judgment_agent.runtime.flow_console import live_blockers
    from types import SimpleNamespace
    flow = dict(status='DRAFT', latest=3, version=3)
    assert len(live_blockers(flow, None)) == 2
    flow['status'] = 'PUBLISHED'
    assert live_blockers(flow, None) == ['未接入正式业务服务']
    services = SimpleNamespace(ready=lambda row:True)
    assert not live_blockers(flow, services)
    flow['latest'] = 4
    assert live_blockers(flow, services)


def test_event_links():
    from judgment_agent.workflows.event_contract import resolve, verify
    from judgment_agent.workflows.event_parallel import preview_contracts
    contracts=preview_contracts()
    verify(contracts)
    contracts['classify']['output']='judgment'
    with pytest.raises(ValueError): verify(contracts)
    for row in contracts.values():
        row['inputs']=[x.replace('classification','judgment') for x in row['inputs']]
    verify(contracts)
    data,links=resolve(contracts,'initial_judge',{'read':1,'classify':2,'graph_path':3})
    assert data['judgment']==2 and links[1]['结果名']=='judgment'
    with pytest.raises(ValueError):resolve(contracts,'initial_judge',{'read':1})


def test_check_base():
    with pytest.raises(HTTPException) as err:
        check_base({'digest':'x','latest':3}, {'digest':'x','latest':2})
    assert err.value.status_code == 409


def test_tree():
    nodes = [dict(node_code='a',node_type='Steps',node_name='组合',parent_code=None,position=1,slot='steps',config={},contract={},remark=''),dict(node_code='b',node_type='Step',node_name='执行',parent_code='a',position=1,slot='steps',config={},contract={},remark='')]
    assert validate(nodes,nodes) == nodes
    for patch in [dict(parent_code='b'),dict(slot='choices'),dict(config={'executor_ref':'eval'}),dict(position=0),dict(node_code='a'),dict(parent_code='unknown'),dict(contract={'sources':['b']})]:
        with pytest.raises(HTTPException):
            validate([nodes[0],dict(nodes[1],**patch)],nodes)
