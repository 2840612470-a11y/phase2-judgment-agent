import os
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError, ProgrammingError


@pytest.mark.parametrize('conflict', [False, True])
def test_public_rehearsal(db, conflict):
    script = Path(__file__).parents[1] / 'scripts' / 'public_config.sql'
    with db.engine.connect() as conn:
        sql = conn.exec_driver_sql
        before = set(inspect(conn).get_table_names(schema='public'))
        if conflict:
            sql('CREATE TABLE public.model (marker int)')
            with pytest.raises(ProgrammingError, match='model'):
                sql(script.read_text(encoding='utf8'))
        else:
            sql("""INSERT INTO phase2.orchestration
                (tenant_id,flow_code,version,format_version,flow_name,options,status,sha256)
                VALUES ('test','demo',3,2,'研判','{}','draft','original')""")
            sql("""INSERT INTO phase2.orchestration_node
                (tenant_id,flow_code,version,node_code,node_type,node_name,position,slot,config,remark)
                VALUES ('test','demo',3,'root','Steps','准备',1,'steps','{}','原备注')""")
            sql(script.read_text(encoding='utf8'))
            assert set(inspect(conn).get_table_names(schema='public')) - before == {
                'model_credential', 'model', 'agent', 'agent_version', 'capability',
                'capability_version', 'orchestration', 'orchestration_node'}
            assert len(inspect(conn).get_columns('orchestration_node', schema='public')) == 12
            assert sql('SELECT remark,contract FROM public.orchestration_node').one() == ('原备注', {})
            assert sql('SELECT sha256 FROM phase2.orchestration').scalar_one() == 'original'
            with pytest.raises(IntegrityError):
                sql("UPDATE public.orchestration_node SET position=0")
        conn.rollback()
        assert set(inspect(conn).get_table_names(schema='public')) == before


def test_full_draft(db):
    from judgment_agent.core.tables import orchestration, orchestration_node
    from test_native_full_local import definition

    source = definition()
    rows = []

    def visit(nodes, parent=None, slot='steps'):
        for position, node in enumerate(nodes, 1):
            code = node['name']
            slots = ('steps', 'else_steps', 'choices')
            config = {k: v for k, v in node.items() if k not in (*slots, 'name', 'type')}
            rows.append({**source['key'], 'node_code': code, 'node_name': code, 'node_type': node['type'],
                         'parent_code': parent, 'slot': slot, 'position': position, 'config': config,
                         'contract': source['contracts'][code], 'remark': code})
            for child_slot in slots:
                visit(node.get(child_slot, []), code, child_slot)

    visit(source['steps'])
    assert len(rows) == 27
    with db.engine.connect() as conn:
        conn.execute(orchestration.insert().values(**source['key'], format_version=2, flow_name='完整流程',
                                                  status='draft', options={}, sha256='legacy'))
        conn.execute(orchestration_node.insert().values(rows))
        conn.exec_driver_sql((Path(__file__).parents[1] / 'scripts/public_config.sql').read_text(encoding='utf8'))
        actual = conn.exec_driver_sql('SELECT * FROM public.orchestration_node').mappings()
        assert {r['node_code']: dict(r) for r in actual} == {r['node_code']: r for r in rows}


@pytest.mark.skipif(os.environ.get('JF_EPHEMERAL_NATIVE') != '1', reason='仅限全新临时集群')
def test_native_readback(db):
    from dataclasses import asdict

    from agno.db.postgres import PostgresDb
    from agno.db.schemas.jobs import QueuedJob
    from agno.run.workflow import WorkflowRunOutput
    from agno.session.workflow import WorkflowSession
    from sqlalchemy.exc import DBAPIError

    old = PostgresDb(db_engine=db.engine, db_schema='phase2_native', job_table='pilot_jobs')
    assert not inspect(db.engine).get_table_names(schema='phase2_native')
    job = QueuedJob('fixture-run', 'workflow', 'demo', 'fixture-session', payload={'digest': 'original'})
    assert old.enqueue_job(asdict(job))['accepted']
    script = (Path(__file__).parents[1] / 'scripts/public_native.sql').read_text(encoding='utf8')
    with pytest.raises(DBAPIError, match='unresolved job'), db.engine.begin() as conn:
        conn.exec_driver_sql(script)
    with db.engine.begin() as conn:
        conn.exec_driver_sql("UPDATE phase2_native.pilot_jobs SET status='completed' WHERE id='fixture-run'")
    old.upsert_session(WorkflowSession(session_id='fixture-session', workflow_id='demo',
                                       session_data={'digest': 'original'}))
    old.upsert_run(WorkflowRunOutput(run_id='fixture-run', session_id='fixture-session',
                                    workflow_id='demo', content='saved'), session_id='fixture-session')
    assert old.get_run('fixture-run').content == 'saved'
    with db.engine.begin() as conn:
        conn.exec_driver_sql(script)
    current = PostgresDb(db_engine=db.engine, db_schema='public', job_table='agno_jobs')
    saved = current.get_job('fixture-run', strict=True)
    assert saved['status'] == 'completed'
    assert saved['session_id'] == 'fixture-session'
    assert saved['payload'] == job.payload
    assert current.get_run('fixture-run').content == 'saved'
    assert current.get_session('fixture-session').session_data['digest'] == 'original'
    assert set(inspect(db.engine).get_table_names(schema='public')) == {
        'agno_sessions', 'agno_jobs', 'agno_runs', 'agno_schema_versions'}


@pytest.mark.parametrize('fault', [None, 'orphan', 'conflict', 'tenant'])
def test_wide_history_merge(business_engine, fault):
    from demo.business_service import store
    from sqlalchemy.exc import DBAPIError

    path = Path(__file__).parents[1] / 'scripts/public_business.sql'
    with business_engine.connect() as conn:
        sql = conn.exec_driver_sql
        sql("INSERT INTO mock_business.task(task_id,tenant_id,event_id,business_version) "
            "VALUES ('T','demo','EVT-CORN-001','v1')")
        sql('''INSERT INTO mock_business.task_form VALUES
            ('T','demo','v1','{"analyst_results":{"U1":{"result":"saved"}}}')''')
        sql('''INSERT INTO mock_business.write_receipt(idempotency_key,tenant_id,request_hash,response)
            VALUES ('K','demo','hash','{"task_id":"T","business_version":"v1","receipt_id":"K",
                    "unit_key":"U1","fields":{"result":"saved"}}')''')
        for n in range(2):
            conn.execute(store.wide.insert().values(
                tenant_id='demo', run_id=f'r{n}', event_id='EVT-CORN-001', version='v1',
                source='archive', subject='corn', region='CN', title='玉米到港量减少',
                category='供给', variety='玉米', description='到港量环比 -12%', changes=[n]))
        if fault:
            sql({'orphan': 'DELETE FROM mock_business.task',
                 'tenant': "UPDATE mock_business.write_receipt SET tenant_id='other'",
                 'conflict': "UPDATE mock_business.task_form SET form='{}'"}[fault])
            with pytest.raises(DBAPIError, match='unmatched'):
                sql(path.read_text(encoding='utf8'))
            conn.rollback()
            assert not inspect(conn).has_table('judgment_wide', schema='public')
            return
        sql(path.read_text(encoding='utf8'))
        row = sql('SELECT * FROM public.judgment_wide').mappings().one()
        assert row['task_id'] == 'T' and row['receipts']['K']['request_hash'] == 'hash'
        assert row['analyst_results']['U1']['result'] == 'saved'
        assert row['evaluation'] == []
        assert [row['history'][r]['changes'] for r in ('r0', 'r1')] == [[0], [1]]
        assert sql('SELECT count(*) FROM mock_business.judgment_wide').scalar_one() == 2
