from sqlalchemy import text

from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db


def rerun_failed_units(db: Db, config: AppConfig, run_id: str) -> list[str]:
    with db.engine.begin() as conn:
        rows = conn.execute(text("""
            UPDATE phase2.flow_job SET status='queued', attempts=0, error=NULL,
                leased_until=NULL, updated_at=now()
            WHERE run_id=:r AND status='failed'
            RETURNING unit_key
        """), {"r": run_id}).scalars().all()
        conn.execute(text(
            "UPDATE phase2.flow_run SET status='running', updated_at=now() "
            "WHERE run_id=:r AND status='failed'"), {"r": run_id})
    return list(rows)
