import asyncio
import json

import pytest
from agno.workflow import Step, StepOutput, Workflow
from judgment_agent.core.config import AppConfig
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.workflows.assembly import assemble_agents
from judgment_agent.workflows.rules import FORM_GROUPS, RuleContext, RuleFailure


class Sink:
    def __init__(self):
        self.results = {}
        self.receipts = {}
        self.writes = 0

    def read_form(self, task_id, *, business_version):
        return {'task_id': task_id, 'business_version': business_version,
                'groups': {**dict.fromkeys(FORM_GROUPS), 'analyst_results': self.results}}

    def write_analysis(self, *, idempotency_key, **data):
        self.writes += 1
        self.results[data['unit_key']] = data['fields']
        receipt = {'receipt_id': idempotency_key, **data}
        self.receipts[idempotency_key] = receipt
        return receipt

    def lookup(self, key):
        return self.receipts.get(key)


def test_native_analysis_chain(monkeypatch):
    from judgment_agent.agents import factory
    calls = []
    original = factory.build_agent

    def build(spec, **kwargs):
        calls.append(kwargs['role'])
        answer = {'summary': 'analysis', 'fields': {'source': 'sample'}, 'evidence': ['sample']}
        return original(spec, **kwargs, outputs={'default': json.dumps(answer)})

    monkeypatch.setattr(factory, 'build_agent', build)
    key = {'tenant_id': 'demo', 'flow_code': 'corn-judgment', 'version': 3}
    spec = {'skills': [], 'skill_digests': {}, 'capabilities': [], 'version': 2, 'schema': 'analysis',
            'instructions': 'test', 'model': {'provider': 'offline', 'authorized': True}}
    contract = {'candidate_versions': {'data_analyst': 2}, 'batch_size': 4, 'output_schema': 'analysis'}
    names = [('collect_reports', 'collect_reports'), ('plan_assignment', 'build_assignment_plan'),
             ('analyst_units', 'dispatch_units'), ('assemble_forms', 'assemble_forms')]
    frozen = {'key': key, 'options': {}, 'agents': {'data_analyst': spec},
              'contracts': {'analyst_units': contract}, 'steps': [
                  {'name': n, 'type': 'Step', 'step_id': n, 'executor_ref': f, 'max_retries': 0} for n, f in names]}
    sink = Sink()
    ctx = RuleContext('r', 'demo', 'e', 'dry-run', 'zh', {'reports': [{'analyst_id': 'a', 'agent': 'data_analyst'}]},
                      {'start': {'event': {'event_id': 'e'}}}, sink)

    def step(name, value):
        def give(step_input):
            return StepOutput(content=value)
        return Step(name=name, executor=give)

    async def run(ctx=ctx, limit=None):
        sink = ctx.sink
        wf = assemble_agents(frozen, snapshot_digest(frozen), key, allowed_skills=set(), allowed_tools=set(),
                             allow_offline_test=True, rule_context=ctx, run_id='r', user_id='ops', config=AppConfig(),
                             grants=frozenset(), receipt_lookup=sink.lookup, analysis_limit=limit or asyncio.Semaphore(4))
        steps = [step('ensure_task', {'task_id': 'T', 'business_version': 'v1'}),
                 step('read_baseline', {'baseline': {'split_limit': 5}}),
                 step('split_topics', {'topics': [{'topic_no': i} for i in range(1, 6)]}), *wf.steps]
        return await Workflow(name='chain', steps=steps, telemetry=False).arun('event', stream=False)

    from dataclasses import replace

    from judgment_agent.models.offline import OfflineModel

    active = peak = 0
    invoke = OfflineModel.ainvoke

    async def measure(self, *args, **kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.02)
            return await invoke(self, *args, **kwargs)
        finally:
            active -= 1

    async def concurrent():
        limit = asyncio.Semaphore(4)
        return await asyncio.gather(*(run(replace(ctx, sink=Sink()), limit) for _ in range(2)))

    with monkeypatch.context() as local:
        local.setattr(OfflineModel, 'ainvoke', measure)
        assert all(r.content['units'] == 5 for r in asyncio.run(concurrent()))
        assert peak == 4 and len(calls) == 10 and active == 0
    calls.clear()
    for _ in range(2):
        result = asyncio.run(run())
        assert result.content['units'] == 5 and len(result.content['form']) == 8
        assert len(calls) == sink.writes == 5
    receipt = next(iter(sink.receipts.values()))
    receipt['business_version'] = 'v2'
    with pytest.raises(RuleFailure, match='版本'):
        asyncio.run(run())
    receipt['business_version'] = 'v1'
    del sink.receipts[receipt['receipt_id']]
    with pytest.raises(RuleFailure, match='缺少回执'):
        asyncio.run(run())
    sink.receipts[receipt['receipt_id']] = receipt
    sink.results['v1:1:a'] = {'summary': 'changed'}
    with pytest.raises(RuleFailure, match='回读'):
        asyncio.run(run())
    assert len(calls) == sink.writes == 5
