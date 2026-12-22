"""Additive staging for the verified 91 demo snapshot. Never switches traffic."""
import argparse
import hashlib
import os
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

HERE = Path(__file__).resolve().parent
TARGET = ('10.88.24.91', 5432, 'judgment', 'deerflow')
BACKUP = '6dbbc012ebfe831bcf4dd40171555298ef3cc01ab0277d0d67048f7c7b4b7dad'
PREFLIGHT = """SELECT current_database(),current_user,
 (SELECT count(*) FROM pg_tables WHERE schemaname='public'),
 (SELECT count(*) FROM phase2_native.pilot_jobs WHERE status IS DISTINCT FROM 'completed')+
 (SELECT count(*) FROM phase2.flow_run WHERE status IS DISTINCT FROM 'verified')+
 (SELECT count(*) FROM phase2.flow_wait)+(SELECT count(*) FROM phase2.flow_job),
 (SELECT count(*) FROM phase2.orchestration_node WHERE tenant_id='demo' AND flow_code='corn-judgment' AND version=3),
 (SELECT count(*) FROM mock_business.judgment_wide WHERE tenant_id='demo' AND event_id='EVT-CORN-001' AND version='v1')"""


def fingerprint(c, tables):
    from psycopg import sql

    c.execute("SET LOCAL TIME ZONE 'UTC'")
    result = hashlib.sha256()
    for schema, table in tables:
        query = sql.SQL('SELECT to_jsonb(t)::text FROM {} t').format(sql.Identifier(schema, table))
        rows = sorted(r[0] for r in c.execute(query))
        result.update(repr((schema, table, rows)).encode())
    result.update(repr(c.execute('SELECT last_value,is_called FROM phase2.run_event_event_id_seq').fetchone()).encode())
    return result.hexdigest()


def check_target(row):
    if row != ('judgment', 'deerflow', 0, 0, 27, 13):
        raise ValueError('目标冲突、未排空或源数据变化')


def connect(write=False):
    url = make_url(dotenv_values(HERE.parent / '.env.91', interpolate=False)['JUDGMENT_DATABASE_DSN'])
    if ((url.host, url.port, url.database, url.username) != TARGET or url.query
            or any(os.getenv(k) for k in ('PGHOSTADDR', 'PGSERVICE', 'PGSERVICEFILE', 'PGOPTIONS'))):
        raise ValueError('错误的开发库地址或连接选项')
    return psycopg.connect(**url.translate_connect_args(database='dbname', username='user'),
                           connect_timeout=6, options='-c search_path=pg_catalog -c lock_timeout=2000 '
                           '-c statement_timeout=20000 -c default_transaction_read_only=' + ('off' if write else 'on'))


def verify(c):
    counts = c.execute("""SELECT
      (SELECT count(*) FROM pg_tables WHERE schemaname='public'),
      (SELECT count(*) FROM public.orchestration_node WHERE version=3),
      (SELECT count(*) FROM public.agno_jobs),(SELECT count(*) FROM public.agno_runs),
      (SELECT count(*) FROM public.agno_sessions),
      (SELECT count(*) FROM public.judgment_wide,LATERAL jsonb_object_keys(history)),
      (SELECT count(*) FROM public.agent),(SELECT count(*) FROM public.agent_version),
      (SELECT count(*) FROM public.capability),(SELECT count(*) FROM public.capability_version),
      (SELECT count(*) FROM public.agno_jobs j JOIN public.agno_runs r ON r.run_id=j.id
        AND r.session_id=j.session_id JOIN public.agno_sessions s ON s.session_id=r.session_id
        JOIN public.judgment_wide w ON w.history ? j.id WHERE j.status='completed'),
      (SELECT count(*) FROM mock_business.judgment_wide a JOIN public.judgment_wide b
        ON b.tenant_id=a.tenant_id AND b.history->a.run_id=to_jsonb(a)),
      (SELECT count(*) FROM public.orchestration_node n JOIN phase2.orchestration_node o
        ON to_jsonb(n)=(to_jsonb(o)-'format_version'-'handler_key') || jsonb_build_object('contract',coalesce(o.contract,'{}')))
      """).fetchone()
    print('tables,nodes,jobs,runs,sessions,history,agents,agent_versions,resources,versions,linked,wide_equal,node_equal', counts)
    if counts != (13, 27, 3, 3, 3, 13, 4, 4, 11, 17, 3, 13, 27):
        raise ValueError('数据核对不一致')


def stage(c):
    for name in ('public_config.sql', 'public_business.sql', 'stage_demo.sql'):
        c.execute((HERE / name).read_text(encoding='utf8'))
    verify(c)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['inspect', 'stage', 'verify'], default='inspect')
    mode = parser.parse_args().mode
    with connect(mode == 'stage') as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        if mode == 'verify':
            return verify(c)
        if mode == 'stage':
            archive = HERE.parent / '.env.backups/judgment-20261222-160407.dump'
            if hashlib.sha256(archive.read_bytes()).hexdigest() != BACKUP:
                raise ValueError('恢复演练备份摘要不匹配')
            c.execute("SELECT pg_advisory_xact_lock(hashtext('judgment.public.v14'))")
        row = c.execute(PREFLIGHT).fetchone()
        print('database,user,public,inflight,nodes,history', row)
        if mode == 'inspect':
            return
        check_target(row)
        c.execute("SET LOCAL judgment.stage='public-v14-create-only'")
        stage(c)
    with connect() as reader:
        verify(reader)


if __name__ == '__main__':
    main()
