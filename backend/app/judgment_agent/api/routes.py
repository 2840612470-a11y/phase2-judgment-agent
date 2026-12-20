from pathlib import Path

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from judgment_agent.auth.context import Actor, resolve_actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.tables import flow_job, flow_run, flow_wait, run_event
from judgment_agent.runtime.dispatch import register_reports
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.waits import ConflictError, PermissionDenied, submit_decision

WEB_DIR = Path(__file__).resolve().parents[1] / "web"


def _actor(user: str | None, token: str | None) -> Actor:
    try:
        return resolve_actor(user, token)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail={"error": "unauthorized"}) from exc


def create_router(db: Db, config: AppConfig, *, preview_runs: set[str] | None = None) -> APIRouter:
    router = APIRouter(prefix="/demo")

    @router.post("/runs")
    def create_run(body: dict, user: str | None = Header(default=None, alias="X-Demo-User"),
                   token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        if actor.role != 'operator':
            raise HTTPException(403, '只读用户不能启动任务')
        if body.get('mode', 'execute') not in ('dry-run', 'execute'):
            raise HTTPException(422, '无效运行模式')
        event_id = body.get("event_id")
        if not event_id:
            raise HTTPException(status_code=422, detail={"error": "invalid_request"})
        try:
            run_id = start_run(
                db, config, tenant_id=actor.tenant_id, user_id=actor.user_id,
                event_id=event_id, flow_code=body.get("flow_code", "corn-judgment"),
                flow_version=body.get("flow_version"), mode=body.get("mode", "execute"),
                scenario=body.get("scenario", "default"),
                language=body.get("language", "zh"), model_code=body.get('model_code') or (
                    'qwen3.6-plus' if preview_runs is not None else None))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"error": str(exc)}) from exc
        if preview_runs is not None:
            preview_runs.add(run_id)
        return {"run_id": run_id}

    @router.post("/runs/{run_id}/advance")
    def advance(run_id: str, single_batch: bool = False, user: str | None = Header(None, alias="X-Demo-User"),
                token: str | None = Header(None, alias="X-Demo-Token")):
        from judgment_agent.runtime.worker import run_once
        actor = _actor(user, token)
        if actor.role != "operator":
            raise HTTPException(403, "只读用户不可执行")
        with db.session_factory() as session:
            row = session.execute(select(flow_run).where(
                flow_run.c.run_id == run_id, flow_run.c.tenant_id == actor.tenant_id,
                flow_run.c.user_id == actor.user_id)).mappings().first()
        if not row:
            raise HTTPException(404, "未找到运行")
        selected = row['snapshot'].get('preview_model')
        if row['mode'] != 'dry-run' or any(
            a['model']['provider'] != 'offline' and not (
                config.features.allow_real_model and a['model']['provider'] == 'aliyun_maas'
                and selected and a['model']['code'] == selected and a['model']['authorized'])
            for a in row['snapshot']['agents'].values()):
            raise HTTPException(403, '仅允许离线或明确选择的已授权模型试运行')
        if row['status'] not in ('running', 'created'):
            return {'processed': 0}
        processed = 0
        for _ in range(1 if single_batch else 32):
            count = run_once(db, config, run_id=run_id)
            processed += count
            if not count:
                break
        return {'processed': processed}

    @router.get("/runs/{run_id}")
    def get_run(run_id: str, user: str | None = Header(default=None, alias="X-Demo-User"),
                token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        with db.session_factory() as session:
            run = session.execute(select(flow_run).where(
                flow_run.c.run_id == run_id)).mappings().first()
            if run is None or run["tenant_id"] != actor.tenant_id:
                raise HTTPException(status_code=404, detail={"error": "run_not_found"})
            jobs = session.execute(select(flow_job).where(
                flow_job.c.run_id == run_id).order_by(flow_job.c.created_at)).mappings().all()
            waits = session.execute(select(flow_wait).where(
                flow_wait.c.run_id == run_id)).mappings().all()
            events = session.execute(select(run_event).where(
                run_event.c.run_id == run_id).order_by(run_event.c.event_id)).mappings().all()
        return {
            "run_id": run["run_id"], "status": run["status"], "mode": run["mode"],
            "language": run["language"], "handoff_status": run["handoff_status"],
            "flow_code": run["flow_code"], "flow_version": run["flow_version"],
            "snapshot_sha256": run["snapshot_sha256"], "state": run["state"],
            "jobs": [dict(j) for j in jobs], "waits": [dict(w) for w in waits],
            "events": [dict(e) for e in events],
        }

    @router.post("/runs/{run_id}/waits/{wait_id}/decision")
    def decide(run_id: str, wait_id: str, body: dict,
               user: str | None = Header(default=None, alias="X-Demo-User"),
               token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        try:
            return submit_decision(db, config, run_id=run_id, wait_id=wait_id,
                                   decision=body.get("decision", ""), actor=actor)
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail={"error": str(exc)}) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail={"error": str(exc)}) from exc

    @router.post("/runs/{run_id}/reports")
    def reports(run_id: str, body: dict,
                user: str | None = Header(default=None, alias="X-Demo-User"),
                token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        try:
            count = register_reports(
                db, config, run_id=run_id, wait_id=body.get("wait_id", ""),
                reports=body.get("reports", []), actor=actor)
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail={"error": str(exc)}) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail={"error": str(exc)}) from exc
        return {"reports": count}

    @router.get("/ui", response_class=HTMLResponse)
    def ui():
        return (WEB_DIR / "index.html").read_text(encoding="utf-8")

    return router
