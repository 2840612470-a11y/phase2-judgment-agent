import json

from sqlalchemy import text

from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.runtime.engine import advance_run
from judgment_agent.runtime.waits import ConflictError, PermissionDenied


def register_reports(db: Db, config: AppConfig, *, run_id: str, wait_id: str,
                     reports: list[dict], actor: Actor) -> int:
    if actor.role != "operator":
        raise PermissionDenied("只读用户不能报到")
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT tenant_id, snapshot, state FROM phase2.flow_run "
            "WHERE run_id=:r FOR UPDATE"), {"r": run_id}).mappings().first()
        if run is None or run["tenant_id"] != actor.tenant_id:
            raise PermissionDenied("运行不属于当前租户")
        wait = conn.execute(text(
            "SELECT status FROM phase2.flow_wait WHERE wait_id=:w AND run_id=:r AND kind='report' FOR UPDATE"),
            {"w": wait_id, "r": run_id}).mappings().first()
        if wait is None or wait["status"] != "pending":
            raise ConflictError("等待点不存在或已处理")
        agents = set(run["snapshot"]["agents"])
        state = dict(run["state"] or {})
        existing = {r["analyst_id"]: r for r in state.get("reports", [])}
        topics = state.get('outputs', {}).get('split_topics', {}).get('topics', [])
        available = {t['topic_no'] for t in topics}
        if not isinstance(reports, list):
            raise ConflictError('报到须为列表')
        for report in reports:
            if not isinstance(report, dict) or report.get('agent') not in ('market_analyst', 'data_analyst'):
                raise ConflictError('仅允许分析师报到')
            aid = report.get('analyst_id')
            if report['agent'] not in agents or not isinstance(aid, str) or not aid.strip():
                raise ConflictError('报到身份无效')
            entry = {'agent': report['agent'], 'analyst_id': aid.strip()}
            if 'topic_nos' in report:
                nums = report['topic_nos']
                if not isinstance(nums, list) or not nums or any(type(n) is not int or n not in available for n in nums):
                    raise ConflictError('认领题号无效')
                entry['topic_nos'] = sorted(set(nums))
            existing[aid.strip()] = entry
        if not existing:
            return 0
        state["reports"] = list(existing.values())
        conn.execute(text(
            "UPDATE phase2.flow_run SET state=CAST(:s AS jsonb), updated_at=now() "
            "WHERE run_id=:r"), {"s": json.dumps(state, ensure_ascii=False), "r": run_id})
        covered = {n for entry in existing.values() for n in entry.get('topic_nos', available)}
        if available - covered:
            return len(existing)  # 已登记但保留等待点，允许后续分析师补报
        conn.execute(text(
            "UPDATE phase2.flow_wait SET status='approved', decided_by=:by, decided_at=now() "
            "WHERE wait_id=:w"), {"by": actor.user_id, "w": wait_id})
    advance_run(db, config, run_id)
    return len(existing)
