"""Identity migration rehearsal. Optional embedded PostgreSQL runs without a network DSN."""
import os
from pathlib import Path
import subprocess

import pytest

SCRIPTS = Path(__file__).parents[1] / 'scripts'


def test_identity_schema_and_migration_agree():
    initial = (SCRIPTS / 'public_config.sql').read_text(encoding='utf8')
    migration = (SCRIPTS / 'migrate_agent_identity.sql').read_text(encoding='utf8')
    for sql in (initial, migration):
        assert 'agent_identity_check' in sql
        assert 'agent_type' in sql and 'ANALYST' in sql and 'GENERAL' in sql
        assert 'analyst_type IS NOT NULL' in sql
    assert 'agent_type' in (SCRIPTS / 'stage_demo.sql').read_text(encoding='utf8')


def test_embedded_identity_migration():
    if not os.environ.get('JUDGMENT_PGLITE_MODULE'):
        pytest.skip('设置本地 PGlite 模块路径后进行内存 PostgreSQL 演练')
    subprocess.run(['node', str(Path(__file__).with_name('identity_rehearsal.cjs'))], check=True)
