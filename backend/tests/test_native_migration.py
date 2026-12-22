import pytest
from judgment_agent.core import db as storage
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.seed_data import FLOW_CODE
from judgment_agent.core.snapshot import build_snapshot, snapshot_digest
from judgment_agent.core.tables import flow_run, orchestration, orchestration_node
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError


def test_public_stage_guards(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'scripts'))
    from migrate_judgment_public import check_target

    check_target(('judgment', 'deerflow', 0, 0, 27, 13))
    for i, bad in enumerate(('postgres', 'other', 1, 1, 26, 12)):
        row = ['judgment', 'deerflow', 0, 0, 27, 13]
        row[i] = bad
        with pytest.raises(ValueError):
            check_target(tuple(row))


def test_upgrade_old_tables(db):
    # Transaction-local legacy fixture: restore the original schema by rollback.
    with db.engine.connect() as conn:
        sql = conn.exec_driver_sql
        sql('ALTER SCHEMA phase2 RENAME TO before_upgrade')
        sql('CREATE SCHEMA phase2')
        sql('''CREATE TABLE phase2.orchestration (
            tenant_id text, flow_code text, version integer, entry text NOT NULL, edges jsonb NOT NULL,
            options jsonb NOT NULL, status text NOT NULL, sha256 text NOT NULL, created_at timestamptz DEFAULT now(),
            PRIMARY KEY(tenant_id,flow_code,version))''')
        sql('''CREATE TABLE phase2.orchestration_node (
            tenant_id text, flow_code text, version integer, node_code text, node_type text NOT NULL,
            handler_key text, position integer NOT NULL, config jsonb NOT NULL,
            PRIMARY KEY(tenant_id,flow_code,version,node_code),
            FOREIGN KEY(tenant_id,flow_code,version) REFERENCES phase2.orchestration,
            CONSTRAINT legacy_position UNIQUE(tenant_id,flow_code,version,position))''')
        sql("INSERT INTO phase2.orchestration VALUES ('t','f',1,'a','[]','{}','published','old')")
        sql("INSERT INTO phase2.orchestration_node VALUES ('t','f',1,'a','FUNCTION','fn',0,'{}')")
        sql('CREATE TABLE phase2.flow_run (LIKE before_upgrade.flow_run INCLUDING ALL)')
        conn.execute(flow_run.insert().values(run_id='r', tenant_id='t', user_id='u', event_id='e',
                     flow_code='f', flow_version=1, snapshot={'old': True}, snapshot_sha256='saved', mode='test'))
        storage.upgrade_schema(conn)
        sql("UPDATE phase2.orchestration SET remark='人工说明'")
        storage.upgrade_schema(conn)
        assert sql('SELECT format_version,entry,edges,sha256,remark FROM phase2.orchestration').one() == (
            1, 'a', [], 'old', '人工说明')
        assert sql('SELECT handler_key,position FROM phase2.orchestration_node').one() == ('fn', 0)
        assert sql('SELECT snapshot,snapshot_sha256 FROM phase2.flow_run').one() == ({'old': True}, 'saved')
        assert not inspect(conn).get_unique_constraints('orchestration_node', schema='phase2')
        check_tree(conn)


def check_tree(conn):
    key = {'tenant_id': 't', 'flow_code': 'f', 'version': 2}
    header = dict(key, format_version=2, options={}, sha256='new', flow_name='测试', status='published')
    conn.execute(orchestration.insert().values(header))
    node = dict(key, node_type='Steps', position=1, config={}, contract={}, slot='steps')
    put = orchestration_node.insert()
    conn.execute(put.values(**node, node_code='root'))
    conn.execute(put.values(**dict(node, node_code='other', position=2, node_type='Condition')))
    for code, parent, slot in [('x', 'root', 'steps'), ('y', 'other', 'steps'), ('z', 'other', 'else_steps')]:
        conn.execute(put.values(**dict(node, node_type='Step', node_code=code, parent_code=parent, slot=slot)))
    for changes in [{}, {'parent_code': 'root'}, {'position': 0}, {'position': 3, 'slot': None},
                    {'position': 3, 'parent_code': 'root', 'slot': ' '},
                    {'position': 3, 'parent_code': 'root', 'contract': []},
                    {'position': 3, 'slot': ''}, {'position': 3, 'handler_key': 'old'},
                    {'position': 3, 'parent_code': 'a'}, {'position': 3, 'node_type': 'AGENT'}]:
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(put.values(**dict(node, node_code='bad', **changes)))
    for changes in [{'entry': 'a'}, {'edges': []}, {'format_version': 1}, {'options': {'steps': []}}]:
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(orchestration.insert().values(**dict(header, version=3, **changes)))


def test_corn_draft(db):
    from judgment_agent.core.seed import stage_corn_draft

    key = {'tenant_id': DEMO_TENANT, 'flow_code': FLOW_CODE}
    with db.session_factory.begin() as session:
        seed_demo(session)
        old = build_snapshot(session, **key)
        assert stage_corn_draft(session, version=2) == stage_corn_draft(session, version=2)
    with db.session_factory.begin() as session:
        assert build_snapshot(session, **key) == old
        header = session.execute(select(orchestration).filter_by(**key, version=2)).mappings().one()
        assert header.status == 'draft' and header.format_version == 2 and header.published_at is None
        nodes = session.execute(select(orchestration_node).filter_by(**key, version=2)).mappings().all()
        assert len(nodes) == 4 and all(n['remark'] and n['node_name'] for n in nodes)
        assert {n['node_code'] for n in nodes if n['parent_code'] == 'prepare'} == {'classify', 'graph_path'}
        with pytest.raises(ValueError):
            stage_corn_draft(session, version=1)


def test_new_database(db):
    with db.engine.begin() as conn:
        check_tree(conn)


def test_remarks_not_in_snapshot(db):
    with db.session_factory.begin() as session:
        seed_demo(session)
        key = {'tenant_id': DEMO_TENANT, 'flow_code': FLOW_CODE}
        before = snapshot_digest(build_snapshot(session, **key))
        for table in storage.CONFIG_TABLES:
            assert session.scalar(select(table.c.remark))
            session.execute(table.update().values(remark='人工说明'))
        seed_demo(session)
        for table in storage.CONFIG_TABLES:
            assert set(session.scalars(select(table.c.remark))) == {'人工说明'}
        assert snapshot_digest(build_snapshot(session, **key)) == before
