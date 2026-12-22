import hashlib
import json
from datetime import UTC, datetime

from judgment_agent.validators.mapping import check_write_fields
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Session

SCHEMA = "mock_business"
metadata = MetaData(schema=SCHEMA)

# 试运行独占一行，只有服务端映射可以选择更新列。
WIDE_FIELDS = {
    'classify':'classification', 'graph_path':'impact_path', 'initial_judge':'trend',
    'release_gate':'release', 'ensure_task':'task_info', 'read_baseline':'baseline',
    'split_topics':'topics', 'plan_assignment':'assignment', 'analyst_units':'analyses',
    'assemble_forms':'coverage', 'cross_review':'judgment', 'check_card':'check_result',
    'revise_card':'revision', 'recheck_card':'recheck', 'finalize_handoff':'handoff',
    'end_unrelated':'termination',
}
EVENT_FIELDS = ('event_id','title','description','variety','category','version','source','subject','region')
wide = Table('judgment_wide', metadata,
    Column('tenant_id', Text, primary_key=True), Column('run_id', Text, primary_key=True),
    *(Column(name, Text, nullable=False) for name in EVENT_FIELDS),
    *(Column(name, JSONB) for name in WIDE_FIELDS.values()),
    Column('changes', JSONB, nullable=False))

event = Table(
    "event", metadata,
    Column("tenant_id", Text, primary_key=True), Column("event_id", Text, primary_key=True),
    Column("title", Text, nullable=False), Column("variety", Text, nullable=False),
    Column("category", Text, nullable=False), Column("description", Text, nullable=False),
    Column("version", Text, nullable=False),
)
baseline = Table(
    "baseline", metadata,
    Column("tenant_id", Text, primary_key=True), Column("event_id", Text, primary_key=True),
    Column("business_version", Text, primary_key=True),
    Column("snapshot_cutoff", Text, nullable=False), Column("indicators", JSONB, nullable=False),
    Column("split_limit", Integer, nullable=False),
)
task = Table(
    "task", metadata,
    Column("task_id", Text, primary_key=True), Column("tenant_id", Text, nullable=False),
    Column("event_id", Text, nullable=False), Column("business_version", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("tenant_id", "event_id", "business_version"),
)
task_form = Table(
    "task_form", metadata,
    Column("task_id", Text, primary_key=True), Column("tenant_id", Text, nullable=False),
    Column("business_version", Text, nullable=False),
    Column("form", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
)
write_receipt = Table(
    "write_receipt", metadata,
    Column("idempotency_key", Text, primary_key=True),
    Column("tenant_id", Text, nullable=False), Column("request_hash", Text, nullable=False),
    Column("response", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

FORM_GROUPS = ("event", "snapshot", "task", "topics", "analyst_plan", "analyst_results",
               "dispatch_log", "evaluation")


class VersionConflict(ValueError):
    pass


class IdempotencyConflict(ValueError):
    pass


def init_db(engine) -> None:
    if engine.url.database == 'judgment':
        raise RuntimeError('旧版业务初始化已停用')
    with engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
        metadata.create_all(conn, checkfirst=True)


def seed_business(engine) -> None:
    with engine.begin() as conn:
        conn.execute(insert(event).values(
            tenant_id="demo", event_id="EVT-CORN-001", title="玉米到港量减少",
            variety="玉米", category="供给", description="到港量环比 -12%", version="v1",
        ).on_conflict_do_nothing())
        conn.execute(insert(baseline).values(
            tenant_id="demo", event_id="EVT-CORN-001", business_version="v1",
            snapshot_cutoff="2026-12-20T00:00:00Z",
            indicators=[{"code": "C51", "name": "玉米到港量"}], split_limit=3,
        ).on_conflict_do_nothing())


def ensure_task(session: Session, *, tenant_id: str, event_id: str,
                business_version: str) -> dict:
    existing = session.execute(select(task).where(
        task.c.tenant_id == tenant_id, task.c.event_id == event_id,
        task.c.business_version == business_version)).mappings().first()
    if existing:
        return {"task_id": existing["task_id"], "business_version": business_version}
    task_id = f"TASK-{event_id}-{business_version}"
    session.execute(insert(task).values(
        task_id=task_id, tenant_id=tenant_id, event_id=event_id, business_version=business_version))
    return {"task_id": task_id, "business_version": business_version}


def _request_hash(task_id: str, business_version: str, unit_key: str, fields: dict) -> str:
    raw = json.dumps({"task_id": task_id, "business_version": business_version,
                      "unit_key": unit_key, "fields": fields}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def write_analysis(session: Session, *, tenant_id: str, task_id: str, business_version: str,
                   unit_key: str, fields: dict, idempotency_key: str) -> tuple[int, dict]:
    check_write_fields(fields)
    t = session.execute(select(task).where(
        task.c.task_id == task_id, task.c.tenant_id == tenant_id)).mappings().first()
    if t is None:
        return 404, {"error": "task_not_found"}
    if t["business_version"] != business_version:
        raise VersionConflict("业务版本已过期")
    request_hash = _request_hash(task_id, business_version, unit_key, fields)
    receipt = session.execute(select(write_receipt).where(
        write_receipt.c.idempotency_key == idempotency_key).with_for_update()).mappings().first()
    if receipt is not None:
        if receipt["request_hash"] != request_hash:
            raise IdempotencyConflict("同键异值")
        return 200, receipt["response"]
    response = {
        "receipt_id": idempotency_key, "task_id": task_id, "business_version": business_version,
        "unit_key": unit_key, "fields": fields,
        "written_at": datetime.now(UTC).isoformat(),
    }
    session.execute(insert(write_receipt).values(
        idempotency_key=idempotency_key, tenant_id=tenant_id, request_hash=request_hash,
        response=response))
    # 并行分析单元更新同一份 JSON 表单，必须串行读改写。
    form_row = session.execute(select(task_form).where(
        task_form.c.task_id == task_id).with_for_update()).mappings().first()
    form = dict(form_row["form"]) if form_row else {}
    results = dict(form.get("analyst_results", {}))
    results[unit_key] = fields
    form["analyst_results"] = results
    form["dispatch_log"] = list(form.get("dispatch_log", [])) + [
        {"unit_key": unit_key, "receipt": idempotency_key}]
    if form_row is None:
        session.execute(insert(task_form).values(
            task_id=task_id, tenant_id=tenant_id, business_version=business_version, form=form))
    else:
        session.execute(task_form.update().where(
            task_form.c.task_id == task_id).values(form=form))
    return 200, response
