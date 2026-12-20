"""初始化 PostgreSQL 表结构与演示种子数据（可重复执行）。

配置统一来自 backend/config/.env（或进程环境变量，环境变量优先）。
运行：在仓库根目录执行 `uv run --project backend python -B scripts/init_db.py`
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
for _path in (str(BACKEND / "app"), str(BACKEND), str(REPO_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from demo.business_service.store import init_db as init_business_db
from demo.business_service.store import seed_business
from judgment_agent.core.config import load_config, load_env_file, require_env
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.core.seed import seed_demo
from sqlalchemy import create_engine


def main() -> int:
    load_env_file()
    config = load_config()
    db = create_db(config)
    try:
        create_schema(db)
        with db.session_factory() as session:
            result = seed_demo(session)
            session.commit()
        print(f"phase2: 新增={result.inserted} 已存在={result.existing}")
    finally:
        db.engine.dispose()

    business_engine = create_engine(require_env(config.database.business_dsn_env),
                                    pool_pre_ping=True)
    try:
        init_business_db(business_engine)
        seed_business(business_engine)
        print("mock_business: 表与种子数据已就绪")
    finally:
        business_engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
