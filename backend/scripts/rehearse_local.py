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
            dsn = f'postgresql+psycopg://judgment_test:{password}@127.0.0.1:55432/judgment_test'
            return subprocess.call([sys.executable, '-B', '-m', 'pytest', '-q', '--tb=short',
                                    'tests/test_public_rehearsal.py', 'tests/test_db_isolation.py'], cwd=backend,
                                   env={**os.environ, 'JF_EPHEMERAL_NATIVE': '1',
                                        'JUDGMENT_TEST_DSN': dsn, 'JUDGMENT_DATABASE_DSN': dsn})
        finally:
            subprocess.run([*ctl, 'stop'], check=True)


if __name__ == '__main__':
    sys.exit(main())
