import argparse
import json
import logging
from typing import Any

from sqlalchemy import text

from judgment_agent.core.config import AppConfig, load_config, load_env_file, require_env
from judgment_agent.core.db import Db, create_db
from judgment_agent.runtime.dryrun import DryRunSink
from judgment_agent.runtime.engine import advance_run, on_job_done
from judgment_agent.runtime.executor import ExecutionContext, NodeExecutor
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.tools.business_http import BusinessHttpClient

logger = logging.getLogger(__name__)


def _client_for(config: AppConfig) -> BusinessHttpClient:
    base_url = require_env(config.business.base_url_env)
    token = require_env(config.business.token_env)
    return BusinessHttpClient(base_url, token, timeout=config.business.timeout_seconds)


def build_sink(db: Db, config: AppConfig, run: Any, client: Any = None) -> Any:
    inner = client or _client_for(config)
    if run["mode"] == "dry-run":
        return DryRunSink(inner, db, tenant_id=run["tenant_id"], run_id=run["run_id"])
    return inner


def upstream_inputs(graph: dict, node_id: str, outputs: dict) -> dict:
    return {edge["from"]: outputs[edge["from"]] for edge in graph["edges"]
            if edge["to"] == node_id and edge["from"] in outputs}


def run_once(db: Db, config: AppConfig, *, client: Any = None, run_id: str | None = None) -> int:
    queue = JobQueue(db, config.queue)
    # 修复作业完成后、推进事务前进程退出的断点。只扫描无在途作业的运行。
    with db.engine.connect() as conn:
        stalled = conn.scalars(text("""
            SELECT r.run_id FROM phase2.flow_run r
            WHERE r.status IN ('created','running')
              AND (CAST(:scope AS text) IS NULL OR r.run_id=:scope)
              AND NOT EXISTS (SELECT 1 FROM phase2.flow_job j WHERE j.run_id=r.run_id
                              AND j.status IN ('queued','running'))
            ORDER BY r.updated_at LIMIT 16
        """), {'scope': run_id}).all()
    for rid in stalled:
        advance_run(db, config, rid)
    jobs = queue.claim(run_id=run_id)
    if not jobs:
        return 0

    def process(job):
        with db.engine.connect() as conn:
            run = conn.execute(text(
                "SELECT * FROM phase2.flow_run WHERE run_id=:r"), {"r": job.run_id}
            ).mappings().first()
        if run is None:
            queue.fail(job.job_id, lease=job.leased_until, error={"error": "run_not_found"})
            return
        state = dict(run["state"] or {})
        ctx = ExecutionContext(
            run_id=run["run_id"], tenant_id=run["tenant_id"], user_id=run["user_id"],
            event_id=run["event_id"], mode=run["mode"], language=run["language"],
            scenario=state.get("scenario", "default"), snapshot=run["snapshot"], config=config,
            db=db, state=state, outputs=dict(state.get("outputs") or {}))
        graph = run["snapshot"]["graph"]
        node = next((n for n in graph["nodes"] if n["id"] == job.node_id), None)
        if node is None:
            queue.fail(job.job_id, lease=job.leased_until, error={"error": "node_not_found"})
            return
        payload = dict(job.payload or {})
        payload.update({
            "upstream": upstream_inputs(graph, job.node_id, ctx.outputs),
            "unit_key": job.unit_key, "idempotency_key": job.idempotency_key,
            "task_version": job.task_version,
            "baseline": (ctx.outputs.get("read_baseline") or {}).get("baseline"),
        })
        owned = None
        try:
            if client is None:
                owned = _client_for(config)
            sink = build_sink(db, config, run, client=client or owned)
            result = NodeExecutor(ctx, sink).execute(node, payload)
            if node.get('function') == 'start' and ctx.mode == 'dry-run':
                result['event'] = sink.read_event(ctx.event_id)
            import os
            if ctx.mode == 'dry-run' and os.getenv('DEMO_WIDE_PREVIEW') == '1':
                from judgment_agent.observability.events import emit_event
                change = (client or owned).preview_update(ctx.run_id, job.node_id, job.unit_key, result)
                with db.session_factory.begin() as session:
                    emit_event(session, run_id=ctx.run_id, node_id=job.node_id, unit_key=job.unit_key,
                               kind='wide_verified', payload={'seq':change['seq'], 'columns':change['columns'],
                               'verified':change['verified'], 'after':change['after'], 'parents':list(payload['upstream'])})
        except Exception as exc:  # noqa: BLE001 - 节点失败写入队列错误并阻断后继
            logger.warning("节点执行失败 job=%s error=%s", job.job_id, type(exc).__name__)
            error = {'error': type(exc).__name__, 'message': str(exc)[:200]}
            if queue.fail(job.job_id, lease=job.leased_until, error=error):
                advance_run(db, config, job.run_id)
            return
        finally:
            if isinstance(owned, BusinessHttpClient):
                owned.close()
        if queue.complete(job.job_id, result, lease=job.leased_until):
            on_job_done(db, config, job, result)

    # 同步 PG 和业务客户端各在线程内使用，不跨作业共享 Session。
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix='judgment') as pool:
        list(pool.map(process, jobs))
    return len(jobs)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.parse_args()
    load_env_file()
    config = load_config()
    db = create_db(config)
    count = run_once(db, config)
    print(json.dumps({"processed": count}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
