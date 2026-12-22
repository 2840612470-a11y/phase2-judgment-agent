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
