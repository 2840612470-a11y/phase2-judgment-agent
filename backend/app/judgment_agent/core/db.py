from dataclasses import dataclass

from sqlalchemy import Connection, Engine, create_engine, inspect
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import AddConstraint, CreateColumn

from judgment_agent.core.config import AppConfig, require_env
from judgment_agent.core.tables import (
    CONFIG_TABLES,
    SCHEMA,
    metadata,
    orchestration,
    orchestration_node,
)


@dataclass(frozen=True)
class Db:
    engine: Engine
    session_factory: sessionmaker[Session]


def create_db(config: AppConfig) -> Db:
    dsn = require_env(config.database.dsn_env)
    engine = create_engine(dsn, pool_pre_ping=True)
    return Db(engine, sessionmaker(engine, expire_on_commit=False))


def create_schema(db: Db) -> None:
    if db.engine.url.database == 'judgment':
        raise RuntimeError('旧版初始化已停用，请使用 public 联调入口')
    with db.engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
        upgrade_schema(conn)


def upgrade_schema(conn: Connection) -> None:
    """Upgrade legacy definitions in the caller's transaction; never rewrite run data."""
    conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('phase2.schema'))")
    metadata.create_all(conn, checkfirst=True)
    inspector = inspect(conn)
    for table in CONFIG_TABLES:
        columns = {c['name']: c for c in inspector.get_columns(table.name, schema=SCHEMA)}
        additions = {'remark'}
        if table is orchestration:
            additions.update(('flow_name', 'format_version', 'published_at'))
        elif table is orchestration_node:
            additions.update(('node_name', 'parent_code', 'slot', 'contract', 'format_version'))
        for column in table.columns:
            if column.name in additions and column.name not in columns:
                ddl = CreateColumn(column).compile(dialect=conn.dialect)
                conn.exec_driver_sql(f'ALTER TABLE {table.fullname} ADD COLUMN {ddl}')
        if table is orchestration:
            for name in ('entry', 'edges'):
                if not columns[name]['nullable']:
                    conn.exec_driver_sql(f'ALTER TABLE {table.fullname} ALTER COLUMN {name} DROP NOT NULL')
        if table is not orchestration and table is not orchestration_node:
            continue
        unique = inspector.get_unique_constraints(table.name, schema=SCHEMA)
        known = {item['name'] for item in unique}
        known.update(item['name'] for item in inspector.get_check_constraints(table.name, schema=SCHEMA))
        known.update(item['name'] for item in inspector.get_foreign_keys(table.name, schema=SCHEMA))
        for constraint in table.constraints:
            if constraint.name and constraint.name not in known:
                conn.execute(AddConstraint(constraint, isolate_from_table=False))
        if table is orchestration_node:
            for index in table.indexes:
                index.create(conn, checkfirst=True)
            for item in unique:
                if item['column_names'] == ['tenant_id', 'flow_code', 'version', 'position']:
                    name = conn.dialect.identifier_preparer.quote_identifier(item['name'])
                    conn.exec_driver_sql(f'ALTER TABLE {table.fullname} DROP CONSTRAINT {name}')
