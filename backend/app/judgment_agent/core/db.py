from dataclasses import dataclass

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from judgment_agent.core.config import AppConfig, require_env
from judgment_agent.core.tables import SCHEMA, metadata


@dataclass(frozen=True)
class Db:
    engine: Engine
    session_factory: sessionmaker[Session]


def create_db(config: AppConfig) -> Db:
    dsn = require_env(config.database.dsn_env)
    engine = create_engine(dsn, pool_pre_ping=True)
    return Db(engine, sessionmaker(engine, expire_on_commit=False))


def create_schema(db: Db) -> None:
    with db.engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
        metadata.create_all(conn, checkfirst=True)
