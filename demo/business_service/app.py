import os
from typing import Annotated

from demo.business_service.auth import Actor, AuthError, resolve_actor
from demo.business_service.store import (
    FORM_GROUPS,
    IdempotencyConflict,
    VersionConflict,
    baseline,
    event,
    task,
    task_form,
    write_analysis,
)
from demo.business_service.store import ensure_task as store_ensure_task
from fastapi import Depends, FastAPI, Header, HTTPException
from judgment_agent.core.config import load_env_file
from judgment_agent.validators.mapping import FieldError
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


def make_engine() -> Engine:
    load_env_file()
    dsn = os.environ.get("JUDGMENT_BUSINESS_DSN")
    if not dsn:
        raise RuntimeError("缺少 JUDGMENT_BUSINESS_DSN")
    return create_engine(dsn)


def _actor(authorization: str | None = Header(default=None)) -> Actor:
    try:
        return resolve_actor(authorization)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail={"error": "unauthorized"}) from exc


ActorDep = Annotated[Actor, Depends(_actor)]


def create_app(engine: Engine | None = None) -> FastAPI:
    load_env_file()
    app = FastAPI(title="demo-business-service")
    state: dict[str, Engine | None] = {"engine": engine}

    def get_engine() -> Engine:
        if state["engine"] is None:
            state["engine"] = make_engine()
        return state["engine"]

    def session() -> Session:
        return Session(get_engine())

    from demo.business_service.store import EVENT_FIELDS, WIDE_FIELDS, wide
    from sqlalchemy.dialects.postgresql import insert

    def scope(actor, rid):
        import re
        if actor.tenant_id != 'demo' or not actor.roles.intersection({'business','operator'}) or not re.fullmatch(r'run-[a-f0-9]{12}', rid):
            raise HTTPException(403, '仅允许演示租户业务服务')
        return (wide.c.tenant_id == actor.tenant_id) & (wide.c.run_id == rid)

    @app.get('/demo/preview/{rid}')
    def get_preview(rid: str, actor: ActorDep):
        with session() as s:
            row = s.execute(select(wide).where(scope(actor, rid))).mappings().first()
            if not row:
                raise HTTPException(404, '未建立试运行宽表')
            return dict(row)

    @app.post('/demo/preview/{rid}')
    def patch_preview(rid: str, body: dict, actor: ActorDep):
        where = scope(actor, rid)
        node, unit, result = body.get('node'), body.get('unit'), body.get('result')
        if not isinstance(node,str) or not isinstance(unit,str) or not unit or not isinstance(result,dict) or not result:
            raise HTTPException(422, '节点结果不合法')
        if node != 'start' and node not in WIDE_FIELDS:
            raise HTTPException(422, '没有字段权限')
        with session() as s, s.begin():
            if node == 'start':
                event_data = result.get('event') or {}
                if event_data.get('event_id') != 'EVT-CORN-001' or not all(event_data.get(k) for k in EVENT_FIELDS):
                    raise HTTPException(422, '样例事件字段不齐')
                values = {k:event_data[k] for k in EVENT_FIELDS}
                s.execute(insert(wide).values(tenant_id=actor.tenant_id, run_id=rid, changes=[], **values).on_conflict_do_nothing())
            row = s.execute(select(wide).where(where).with_for_update()).mappings().first()
            if not row:
                raise HTTPException(409, '请先读取事件')
            if node != 'start':
                field = WIDE_FIELDS[node]
                if node == 'analyst_units':
                    from judgment_agent.validators.mapping import check_write_fields
                    check_write_fields(result.get('fields'))
                    values = {field:dict(row[field] or {}) | {unit:result['fields']}}
                else:
                    values = {field:{k:v for k,v in result.items() if k != 'form'}}
            changes = row['changes']
            previous = next((x for x in changes if x['unit']==unit and x['node']==node), None)
            delta = {unit:result['fields']} if node=='analyst_units' else values
            if previous:
                if previous['after'] != delta:
                    raise HTTPException(409, '重复写入内容不一致')
                return previous
            change = {"node": node, "unit": unit, "columns": list(values), "after": delta, "seq": len(changes)+1}
            s.execute(wide.update().where(where).values(**values, changes=changes+[change]))
            return change

    @app.get('/demo/arrivals/{event_id}')
    def arrivals(event_id: str, actor: ActorDep):
        if actor.tenant_id != 'demo' or event_id != 'EVT-CORN-001':
            raise HTTPException(404, '未找到样例')
        return {"event_id": event_id, "tonnes": 2380, "change_pct": -12, "source": 'SYNTHETIC'}

    @app.get("/demo/events/{event_id}")
    def read_event(event_id: str, actor: ActorDep):
        with session() as s:
            row = s.execute(select(event).where(
                event.c.tenant_id == actor.tenant_id,
                event.c.event_id == event_id)).mappings().first()
        if row is None:
            raise HTTPException(status_code=404, detail={"error": "event_not_found"})
        data = {k: row[k] for k in ('event_id','title','variety','category','description','version')}
        if actor.tenant_id == 'demo' and event_id == 'EVT-CORN-001':
            data.update(source='模拟资讯', subject='玉米到港供应', region='模拟港区')
        return data

    @app.get("/demo/events/{event_id}/baseline")
    def read_baseline_preview(event_id: str, actor: ActorDep,
                              business_version: str = "v1"):
        with session() as s:
            row = s.execute(select(baseline).where(
                baseline.c.tenant_id == actor.tenant_id, baseline.c.event_id == event_id,
                baseline.c.business_version == business_version)).mappings().first()
        if row is None:
            raise HTTPException(status_code=404, detail={"error": "baseline_not_found"})
        return {"event_id": event_id, "snapshot_cutoff": row["snapshot_cutoff"],
                "indicators": row["indicators"], "split_limit": row["split_limit"],
                "business_version": business_version, "persisted": False}

    @app.get("/demo/tasks/{task_id}/inputs")
    def read_baseline(task_id: str, actor: ActorDep):
        with session() as s:
            t = s.execute(select(task).where(
                task.c.task_id == task_id,
                task.c.tenant_id == actor.tenant_id)).mappings().first()
            if t is None:
                raise HTTPException(status_code=404, detail={"error": "task_not_found"})
            b = s.execute(select(baseline).where(
                baseline.c.tenant_id == actor.tenant_id, baseline.c.event_id == t["event_id"],
                baseline.c.business_version == t["business_version"])).mappings().first()
        if b is None:
            raise HTTPException(status_code=404, detail={"error": "baseline_not_found"})
        return {"task_id": task_id, "snapshot_cutoff": b["snapshot_cutoff"],
                "indicators": b["indicators"], "split_limit": b["split_limit"],
                "business_version": t["business_version"]}

    @app.post("/demo/tasks")
    def create_or_get_task(body: dict, actor: ActorDep):
        event_id = body.get("event_id")
        business_version = body.get("business_version")
        if not event_id or not business_version:
            raise HTTPException(status_code=422, detail={"error": "invalid_request"})
        with session() as s:
            ev = s.execute(select(event).where(
                event.c.tenant_id == actor.tenant_id,
                event.c.event_id == event_id)).first()
            if ev is None:
                raise HTTPException(status_code=404, detail={"error": "event_not_found"})
            result = store_ensure_task(s, tenant_id=actor.tenant_id, event_id=event_id,
                                       business_version=business_version)
            s.commit()
        return result

    @app.get('/demo/receipts/{key}')
    def receipt_lookup(key: str, actor: ActorDep):
        from demo.business_service.store import write_receipt

        if not actor.roles.intersection({'business', 'operator'}):
            raise HTTPException(status_code=403, detail='forbidden')
        with session() as s:
            row = s.execute(select(write_receipt.c.response).filter_by(
                tenant_id=actor.tenant_id, idempotency_key=key)).one_or_none()
        return {'status': 'absent'} if row is None else {'status': 'committed', 'receipt': row.response}

    @app.post("/demo/field-updates")
    def field_updates(body: dict, actor: ActorDep):
        required = ("task_id", "business_version", "unit_key", "idempotency_key", "fields")
        if any(not body.get(key) for key in required):
            raise HTTPException(status_code=422, detail={"error": "invalid_request"})
        try:
            with session() as s:
                status, payload = write_analysis(
                    s, tenant_id=actor.tenant_id, task_id=body["task_id"],
                    business_version=body["business_version"], unit_key=body["unit_key"],
                    fields=body["fields"], idempotency_key=body["idempotency_key"])
                if status == 200:
                    s.commit()
        except FieldError as exc:
            raise HTTPException(status_code=422,
                                detail={"error": "invalid_field", "detail": str(exc)}) from exc
        except VersionConflict as exc:
            raise HTTPException(status_code=409, detail={"error": "version_conflict"}) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409,
                                detail={"error": "idempotency_conflict"}) from exc
        if status != 200:
            raise HTTPException(status_code=status, detail=payload)
        return payload

    @app.get("/demo/tasks/{task_id}/form")
    def read_form(task_id: str, actor: ActorDep):
        with session() as s:
            t = s.execute(select(task).where(
                task.c.task_id == task_id,
                task.c.tenant_id == actor.tenant_id)).mappings().first()
            form = s.execute(select(task_form).where(
                task_form.c.task_id == task_id)).mappings().first()
        if t is None:
            raise HTTPException(status_code=404, detail={"error": "task_not_found"})
        stored = dict(form["form"]) if form else {}
        groups = {name: stored.get(name, [] if name == "evaluation" else {})
                  for name in FORM_GROUPS}
        groups["task"] = groups["task"] or {"task_id": task_id,
                                            "business_version": t["business_version"]}
        return {"task_id": task_id, "business_version": t["business_version"], "groups": groups}

    return app
