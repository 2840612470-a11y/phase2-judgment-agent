"""Local-only Agno chain: synthetic model, real loopback HTTP and isolated Postgres."""
import asyncio
import json
import multiprocessing
import os
from unittest.mock import patch

from judgment_agent.agents import factory
from judgment_agent.core.config import AppConfig
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.tools.business_http import BusinessHttpClient
from judgment_agent.workflows.assembly import assemble_agents
from judgment_agent.workflows.rules import RuleContext
from test_business_http import business  # noqa: F401


def definition():
    roles = {'classifier': 'classification', 'graph_analyst': None, 'initial_judge': 'initial_judge',
             'topic_splitter': 'topic_split', 'market_analyst': 'analysis', 'data_analyst': 'analysis',
             'cross_analyst': None, 'card_checker': 'card_check'}
    specs = {role: {'version': 2, 'schema': schema, 'skills': [], 'skill_digests': {}, 'capabilities': [],
                    'instructions': 'local test', 'model': {'provider': 'offline', 'authorized': True}}
             for role, schema in roles.items()}
    contracts = {}

    def step(name, target=None, **contract):
        contracts[name] = contract
        target = target or name
        field = 'agent_id' if target in roles else 'executor_ref'
        return {'name': name, 'type': 'Step', 'step_id': name, field: target, 'max_retries': 0}

    def group(name, kind, children, **cfg):
        contracts[name] = {}
        return {'name': name, 'type': kind, 'choices' if kind == 'Router' else 'steps': children, **cfg}

    route = group('release_route', 'Router', [step('approved', 'record_decision'),
                  step('needs_human', 'record_decision'), step('rejected', 'stop_rejected')],
                  selector='select_release', selector_type='function')
    revision = group('revision_steps', 'Steps', [step('revise_card', 'cross_analyst'), step('recheck_card', 'card_checker')])
    loop = group('revise_once', 'Loop', [revision], max_iterations=1, end_condition='revision_finished', end_condition_type='function')
    steps = [group('prepare', 'Parallel', [step('classify', 'classifier'), step('graph_path', 'graph_analyst')]),
             step('initial_judge'), group('relevance', 'Condition', [step('release_gate', 'release_decision', threshold=80), route],
             evaluator='is_related', evaluator_type='function', else_steps=[step('end_unrelated')]),
             step('human_confirm', 'review_gate', review_when='needs_human', on_reject='cancel', on_timeout='cancel', require_approved=True),
             step('ensure_task'), step('read_baseline'), step('split_topics', 'topic_splitter'), step('collect_reports'),
             step('plan_assignment', 'build_assignment_plan'), step('analyst_units', 'dispatch_units', batch_size=4,
             output_schema='analysis', candidate_versions={'data_analyst': 2, 'market_analyst': 2}),
             step('assemble_forms'), step('cross_review', 'cross_analyst'), step('check_card', 'card_checker'),
             group('revision_gate', 'Condition', [loop], evaluator='needs_revision', evaluator_type='function'),
             step('finalize_handoff')]
    assert len(contracts) == 27
    return {'key': {'tenant_id': 'demo', 'flow_code': 'corn-judgment', 'version': 3}, 'options': {},
            'agents': specs, 'contracts': contracts, 'steps': steps}


def execute(url, crash, log):
    assert url.startswith('http://127.0.0.1:') and url.split(':')[-1].isdigit()
    client = BusinessHttpClient(url, 'tok-demo')
    event = client.read_event('EVT-CORN-001')
    reports = [{'agent': 'data_analyst', 'analyst_id': 'a', 'topic_nos': list(range(1, 13))},
               {'agent': 'market_analyst', 'analyst_id': 'b', 'topic_nos': [13]}]
    ctx = RuleContext('local', 'demo', 'EVT-CORN-001', 'dry-run', 'zh', {'reports': reports}, {'start': {'event': event}}, client)
    original = factory.build_agent
    write = client.write_analysis
    counts = {'card_checker': 0, 'cross_analyst': 0}

    def commit(**kwargs):
        receipt = write(**kwargs)
        if crash and client.write_requests == 12:
            os._exit(72)  # Child only: after HTTP commit, before returning to Workflow.
        return receipt

    def build(spec, **kwargs):
        role = kwargs['role']
        # Agno reuses one registered role for both the original and revised steps.
        if role in counts:
            return original(spec, **kwargs)
        answer = {'related': True, 'confidence': 95}
        if role == 'topic_splitter':
            answer = {'topics': [{'topic_no': i} for i in range(1, 14)]}
        if spec['schema'] == 'analysis':
            answer = {'summary': 'local', 'fields': {'source': 'fixture'}, 'evidence': ['fixture']}
        agent = original(spec, **kwargs, outputs={'default': json.dumps(answer)})
        if spec['schema'] == 'analysis':
            invoke = agent.arun

            async def tracked(payload, **options):
                with log.open('a', encoding='utf8') as handle:
                    handle.write(json.loads(payload)['unit']['unit_key'] + '\n')
                return await invoke(payload, **options)

            agent.arun = tracked
        return agent

    client.write_analysis = commit
    frozen = definition()
    from judgment_agent.models.offline import OfflineModel

    content = OfflineModel._content

    def respond(model, messages):
        role = model.role
        if role not in counts:
            return content(model, messages)
        counts[role] += 1
        if role == 'card_checker':
            return json.dumps({'decision': 'revise' if counts[role] == 1 else 'pass'})
        return json.dumps({'revision': counts[role]})

    with patch.object(factory, 'build_agent', build), patch.object(OfflineModel, '_content', respond):
        wf = assemble_agents(frozen, snapshot_digest(frozen), frozen['key'], allowed_skills=set(), allowed_tools=set(),
                             allow_offline_test=True, rule_context=ctx, run_id='local', user_id='ops', config=AppConfig(),
                             grants=frozenset(), receipt_lookup=client.lookup_receipt, analysis_limit=asyncio.Semaphore(4))
        result = asyncio.run(wf.arun(json.dumps(event), stream=False))
    client.close()
    assert result.content['handoff_status'] == 'READY_FOR_REPORT' and not result.content['published']
    assert counts['cross_analyst'] == counts['card_checker'] == 2
    assert json.loads(result.content['judgment']) == {'revision': 2}
    return client.write_requests


def test_full_recovery(business, tmp_path):  # noqa: F811
    log = tmp_path / 'invocations.txt'
    worker = multiprocessing.get_context('spawn').Process(target=execute, args=(business, True, log))
    worker.start()
    worker.join(90)
    if worker.is_alive():
        worker.terminate()
        worker.join()
    assert worker.exitcode == 72
    assert len(log.read_text().splitlines()) == 12
    assert execute(business, False, log) == 1
    keys = log.read_text().splitlines()
    assert len(keys) == len(set(keys)) == 13 and keys[-1] == 'v1:13:b'
    client = BusinessHttpClient(business, 'tok-demo')
    task = client.create_task(event_id='EVT-CORN-001', business_version='v1')
    groups = client.read_form(task['task_id'], business_version='v1')['groups']
    assert len(groups['dispatch_log']) == 13 and set(groups['analyst_results']) == set(keys)
    client.close()


def test_queue_review(business, business_engine, monkeypatch):  # noqa: F811
    import pytest
    from agno.db.postgres import PostgresDb
    from agno.db.schemas.jobs import QueuedJob
    from agno.os.job_queue import QueueConfig, QueueWorker, resolve_queue_store
    from fastapi import HTTPException
    from judgment_agent.models.offline import OfflineModel
    from judgment_agent.runtime.native_jobs import full_workflow, review_job

    client = BusinessHttpClient(business, 'tok-demo')
    event = client.read_event('EVT-CORN-001')
    snap = {'definition': definition(), 'event': {**event, 'version': 'v1'},
            'reports': [{'agent': 'data_analyst', 'analyst_id': 'a'}]}
    db = PostgresDb(db_engine=business_engine, db_schema='queue_review', job_table='jobs')
    db.ensure_jobs_table()
    cfg = QueueConfig(durable=True, deployment_id='corn-pilot', max_attempts=1, poll_interval=0.1)
    limit = asyncio.Semaphore(4)
    calls = []

    def answer(model, messages):
        calls.append(model.role)
        return json.dumps({'topic_splitter': {'topics': [{'topic_no': 1}]},
                           'data_analyst': {'summary': 'local', 'fields': {'source': 'fixture'}, 'evidence': []},
                           'card_checker': {'decision': 'pass'}, 'cross_analyst': {'summary': 'local'}}.get(
                               model.role, {'related': True, 'confidence': 72}))

    monkeypatch.setattr(OfflineModel, '_content', answer)

    def resolve(component_type, component_id, **kwargs):
        return full_workflow(db, component_id, snap, client, limit, config=AppConfig(), grants=frozenset(),
                             allowed_skills=set(), allowed_tools=set(), allow_offline_test=True)

    async def leg(rid, expected):
        worker = QueueWorker(resolve_queue_store(cfg, db), resolve, cfg)
        await worker.start()
        try:
            async with asyncio.timeout(45):
                while (job := db.get_job(rid))['status'] in ('queued', 'running'):
                    await asyncio.sleep(0.1)
            assert job['status'] == expected, str(job.get('error'))[:250]
        finally:
            await worker.stop()

    async def exercise():
        for decision, terminal in [('reject', 'cancelled'), ('approve', 'completed')]:
            rid = 'run-' + os.urandom(6).hex()
            job = QueuedJob(id=rid, component_type='workflow', component_id=rid, session_id='pilot-' + rid,
                            user_id='ops', deployment_id='corn-pilot', idempotency_key=rid,
                            payload={'input': json.dumps(event), 'kwargs': {}})
            assert db.enqueue_job(job.to_dict())['accepted']
            await leg(rid, 'paused')
            assert not client.write_requests
            with pytest.raises(HTTPException):
                review_job(db, rid, decision, 99)
            review_job(db, rid, decision, 1)
            with pytest.raises(HTTPException):
                review_job(db, rid, 'reject', 1)
            await leg(rid, terminal)
            assert client.write_requests == int(decision == 'approve')
        assert calls.count('classifier') == 2 and calls.count('data_analyst') == 1

    try:
        asyncio.run(exercise())
    finally:
        client.close()
