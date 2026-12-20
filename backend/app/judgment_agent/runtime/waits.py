import json
from dataclasses import asdict

from sqlalchemy import insert, text

from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.tables import run_event
from judgment_agent.runtime.engine import advance_run


class PermissionDenied(PermissionError):
    pass


class ConflictError(ValueError):
    pass


def submit_decision(db: Db, config: AppConfig, *, run_id: str, wait_id: str,
                    decision: str, actor: Actor) -> dict:
    if decision not in ("approve", "reject"):
        raise ConflictError(f"非法决定: {decision}")
    if actor.role != "operator":
        raise PermissionDenied("只读用户不能恢复等待节点")
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT tenant_id, status FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"),
            {"r": run_id}).mappings().first()
        if run is None or run["tenant_id"] != actor.tenant_id:
            raise PermissionDenied("运行不属于当前租户")
        wait = conn.execute(text(
            "SELECT wait_id, node_id, status, decision FROM phase2.flow_wait "
            "WHERE wait_id=:w AND run_id=:r AND kind='human' FOR UPDATE"),
            {"w": wait_id, "r": run_id}).mappings().first()
        if wait is None:
            raise ConflictError("等待点不存在")
        if wait["status"] != "pending":
            previous = (wait["decision"] or {}).get("decision")
            if previous == decision:
                return {"wait_id": wait_id, "status": wait["status"]}
            raise ConflictError("等待点已有冲突决定")
        new_status = "approved" if decision == "approve" else "rejected"
        conn.execute(text("""
            UPDATE phase2.flow_wait SET status=:s, decision=CAST(:d AS jsonb),
                decided_by=:by, decided_at=now() WHERE wait_id=:w
        """), {"s": new_status, "w": wait_id,
               "d": json.dumps({"decision": decision, "actor": asdict(actor)},
                               ensure_ascii=False),
               "by": actor.user_id})
        conn.execute(insert(run_event).values(
            run_id=run_id, node_id=wait["node_id"], kind="wait_decision",
            payload={"decision": decision, "actor": actor.user_id}))
        if decision == "reject":
            conn.execute(text(
                "UPDATE phase2.flow_run SET status='cancelled', updated_at=now() "
                "WHERE run_id=:r"), {"r": run_id})
    if decision == "approve":
        advance_run(db, config, run_id)
    return {"wait_id": wait_id, "status": new_status}
