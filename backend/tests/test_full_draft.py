import json
from pathlib import Path

from demo.business_service.local_contract import local_rules, module_nodes
from judgment_agent.workflows.event_contract import validate_tree
from judgment_agent.tools.module_rules import authorized_bindings


def test_complete_contract_and_module_scope():
    rows = json.loads((Path(__file__).parents[1]/'scripts/corn_judgment_draft.json').read_bytes())
    nodes, contracts, groups = validate_tree(rows)
    assert len(groups['relevance', 'choices']) == 3
    assert len(groups['release_route', 'choices']) == 4
    assert 'trend_snapshot' in contracts['initial_judge']['inputs']
    assert 'checked_trend' in contracts['release_route']['inputs']
    assert 'baseline' in contracts['freeze_baseline']['inputs']
    assert 'snapshot' in contracts['split_topics']['inputs']
    assert 'report_receipt' in contracts['finish']['inputs']
    cfg = local_rules()
    subset = module_nodes(rows, cfg['module'])
    validate_tree(subset)
    assert len(subset) < len(nodes)
    grants = {(cfg['module'],k):v['source'] for k,v in cfg['stages'].items()}
    assert authorized_bindings(subset, grants) == grants
    assert cfg['stages']['initial_judge']['output_schema']['properties']['outlook']['minLength'] == 1


def test_replay_uses_full_tree_and_limits_scope():
    from demo.business_service.local_console import debug_tree
    rows = json.loads((Path(__file__).parents[1]/'scripts/corn_judgment_draft.json').read_bytes())
    snap = debug_tree(rows, 'event_library')
    assert snap['tree'] == rows
    assert 'initial_judge' in snap['scope_codes']
    assert 'ensure_task' not in snap['scope_codes']


def test_empty_outlook_is_rejected():
    import pytest
    from demo.business_service.local_rehearsal import schema_for
    model = schema_for(local_rules()['stages']['initial_judge'])
    for empty in ('', '   ', None):
        with pytest.raises(ValueError):
            model.validate(dict(outlook=empty, basis=['a','b'], signals=['a','b','c']))


def test_native_routing_and_contract_delivery():
    """Exercise real Agno containers with test-only step executors and symbolic ports."""
    import asyncio
    from agno.workflow import Step, StepOutput
    from judgment_agent.runtime.bound_step import native_tree
    from judgment_agent.workflows.event_contract import resolve
    rows = json.loads((Path(__file__).parents[1]/'scripts/corn_judgment_draft.json').read_bytes())
    nodes, contracts, groups = validate_tree(rows)

    async def run(choice, revision):
        values = {'request':'test'}
        decisions = {'relevance':'related','release_route':choice,'revision_gate':revision,
                     'report_route':'trigger_quick' if choice=='approve_quick' else 'normal_finish'}
        def execute(code, binding):
            async def invoke(step_input):
                resolve(contracts, code, values)
                values[code] = code
                return StepOutput(content=code, stop=nodes[code]['config'].get('stop') is True)
            return Step(name=code,executor=invoke,max_retries=0,skip_on_failure=False)
        def control(code,node,choices):
            def choose(step_input):
                resolve(contracts,code,values)
                values[code] = decisions[code]
                return values[code]
            return choose
        workflow = native_tree(nodes,groups,execute,control,'offline-routing','contract-test',None)
        result = await workflow.arun(input='test',stream=False)
        assert result.status.value.lower() == 'completed'
        assert choice in values
        if choice=='reject':
            assert 'ensure_task' not in values
        else:
            assert 'finish' in values
            assert ('revise_card' in values) is revision
            assert ('trigger_quick' in values) == (choice=='approve_quick')
    for choice in ('approve','approve_quick','human_confirm','reject'):
        asyncio.run(run(choice,choice=='approve_quick'))


def test_historical_input_matches_exact_output_without_fabricating_receipts():
    from demo.business_service.local_console import explain_step
    rows = {'a':{'output':{'x':1}}, 'b':{'status':'failed','动作':[
        {'kind':'model','输入':[{'role':'user','content':'{"data":{"x":1}}'}]},
        {'kind':'model','输出':'{"item":""}'}, {'kind':'failure','类型':'ValidationError'}]}}
    tree = [{'node_code':'a','contract':{'output':'data'}},{'node_code':'b','contract':{'inputs':['data']}}]
    explain_step(rows['b'], tree[1], tree, rows, {'fields':{'item':'text'}})
    assert rows['b']['输入比对'][0]['来源节点']=='a'
    assert rows['b']['异常字段']==['item']
    assert '上游' not in rows['b'] and 'output' not in rows['b']
    rows['a']['output']={'x':2}
    explain_step(rows['b'], tree[1], tree, rows, {})
    assert not rows['b']['输入比对']
