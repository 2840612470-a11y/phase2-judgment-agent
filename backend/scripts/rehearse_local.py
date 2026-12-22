"""Run migration tests on a fresh ephemeral loopback cluster only."""
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg
from psycopg import sql


def main():
    backend = Path(__file__).resolve().parents[1]
    binary = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='judgment-rehearsal-') as directory:
        root = Path(directory)
        admin = secrets.token_hex(24)
        password = secrets.token_hex(24)
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
            f.write(admin.encode() + b'\n')
        data = root / 'db'
        subprocess.run([binary / 'initdb.exe', '-D', data, '-U', 'local_admin', '-A', 'scram-sha-256',
                        '--pwfile=' + f.name, '--no-locale', '-E', 'UTF8'], check=True, stdout=subprocess.DEVNULL)
        ctl = [binary / 'pg_ctl.exe', '-D', data, '-w']
        subprocess.run([*ctl, '-l', root / 'log', '-o', '-h 127.0.0.1 -p 55432', 'start'], check=True)
        try:
            with psycopg.connect(host='127.0.0.1', port=55432, user='local_admin', password=admin,
                                 dbname='postgres', autocommit=True) as conn:
                conn.execute(sql.SQL('CREATE ROLE judgment_test LOGIN PASSWORD {}').format(sql.Literal(password)))
                conn.execute('CREATE DATABASE judgment_test OWNER judgment_test')
                conn.execute('ALTER DATABASE judgment_test SET judgment.test_scope TO $$isolated$$')
            if len(sys.argv) == 4 and sys.argv[2] == '--restore':
                archive = Path(sys.argv[3]).resolve(strict=True)
                env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PG')}
                restore = backend / '.env.backups' / 'pgsql' / 'bin' / 'pg_restore.exe'
                subprocess.run([restore, '-w', '--no-owner', '--no-acl',
                                '--single-transaction', '-h', '127.0.0.1', '-p', '55432',
                                '-U', 'judgment_test', '-d', 'judgment_test', archive],
                               env={**env, 'PGPASSWORD': password}, check=True)
                with psycopg.connect(host='127.0.0.1', port=55432, user='judgment_test',
                                     password=password, dbname='judgment_test') as restored:
                    schemas = ['phase2', 'phase2_native', 'mock_business']
                    tables = restored.execute('SELECT schemaname,tablename FROM pg_tables '
                                              'WHERE schemaname=ANY(%s)', (schemas,)).fetchall()
                    if len(tables) != 22:
                        raise ValueError('unexpected source tables')
                    for schema, table in sorted(tables):
                        count = sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(schema, table))
                        print(schema, table, restored.execute(count).fetchone()[0])
                    from migrate_judgment_public import fingerprint, stage

                    print('source data digest:', fingerprint(restored, sorted(tables)))

                    restored.execute('SET LOCAL search_path=pg_catalog')
                    stage(restored)
                    print('public tables, nodes, jobs, runs, sessions, history:', restored.execute(
                        "SELECT (SELECT count(*) FROM pg_tables WHERE schemaname='public'),"
                        '(SELECT count(*) FROM public.orchestration_node),'
                        '(SELECT count(*) FROM public.agno_jobs),(SELECT count(*) FROM public.agno_runs),'
                        '(SELECT count(*) FROM public.agno_sessions),'
                        '(SELECT count(*) FROM public.judgment_wide,LATERAL jsonb_object_keys(history))'
                    ).fetchone())
                return 0
            dsn = f'postgresql+psycopg://judgment_test:{password}@127.0.0.1:55432/judgment_test'
            return subprocess.call([sys.executable, '-B', '-m', 'pytest', '-q', '--tb=short',
                                    'tests/test_public_rehearsal.py', 'tests/test_db_isolation.py'], cwd=backend,
                                   env={**os.environ, 'JF_EPHEMERAL_NATIVE': '1',
                                        'JUDGMENT_TEST_DSN': dsn, 'JUDGMENT_DATABASE_DSN': dsn})
        finally:
            subprocess.run([*ctl, 'stop'], check=True)


if __name__ == '__main__':
    sys.exit(main())
