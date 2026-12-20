import json
import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy import insert, text

from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.snapshot import build_snapshot, snapshot_digest
from judgment_agent.core.tables import flow_run
from judgment_agent.runtime.queue import Job, JobQueue, make_idempotency_key
from judgment_agent.workflows.conditions import evaluate_condition

TERMINAL = ("completed", "failed", "cancelled")


def start_run(db: Db, config: AppConfig, *, tenant_id: str, user_id: str, event_id: str,
              flow_code: str, flow_version: int | None = None, mode: str = "execute",
              scenario: str = "default", language: str = "zh",
              business_version: str = "v1", model_code: str | None = None) -> str:
    with db.session_factory() as session:
        snapshot = build_snapshot(session, tenant_id=tenant_id, flow_code=flow_code,
                                  flow_version=flow_version)
        if model_code is not None:
            from judgment_agent.models.maas import bind_preview
            if mode != 'dry-run' or not config.features.allow_real_model:
                raise ValueError('真实模型选择仅限已启用的试运行')
            bind_preview(session, snapshot, model_code)
        digest = snapshot_digest(snapshot)
        run_id = "run-" + uuid.uuid4().hex[:12]
        session.execute(insert(flow_run).values(
            run_id=run_id, tenant_id=tenant_id, user_id=user_id, event_id=event_id,
            flow_code=flow_code, flow_version=snapshot["flow_version"], snapshot=snapshot,
            snapshot_sha256=digest, mode=mode, language=language, status="created",
            state={"scenario": scenario, "business_version": business_version,
                   "outputs": {}, "reports": []}))
        session.commit()
    advance_run(db, config, run_id)
    return run_id


def ensure_wait(db: Db, run_id: str, node_id: str, kind: str, payload: dict) -> str:
    with db.engine.begin() as conn:
        existing = conn.execute(text(
            "SELECT wait_id FROM phase2.flow_wait "
            "WHERE run_id=:r AND node_id=:n AND status='pending'"
        ), {"r": run_id, "n": node_id}).scalar_one_or_none()
        if existing:
            return existing
        wait_id = "wait-" + uuid.uuid4().hex[:10]
        conn.execute(text("""
            INSERT INTO phase2.flow_wait (wait_id, run_id, node_id, kind, payload)
            VALUES (:w, :r, :n, :k, CAST(:p AS jsonb))
            ON CONFLICT (run_id, node_id) DO NOTHING
        """), {"w": wait_id, "r": run_id, "n": node_id, "k": kind,
               "p": json.dumps(payload, ensure_ascii=False)})
        row = conn.execute(text(
            "SELECT wait_id FROM phase2.flow_wait WHERE run_id=:r AND node_id=:n"
        ), {"r": run_id, "n": node_id}).scalar_one()
        return row


def advance_run(db: Db, config: AppConfig, run_id: str,
                now: datetime | None = None) -> str:
    queue = JobQueue(db, config.queue)
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT * FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"), {"r": run_id}
        ).mappings().first()
        if run is None:
            raise ValueError(f"运行不存在: {run_id}")
        if run["status"] in TERMINAL:
            return run["status"]
        snapshot = run["snapshot"]
        graph = snapshot["graph"]
        state = dict(run["state"] or {})
        outputs = state.setdefault("outputs", {})
        waits = conn.execute(text(
            "SELECT * FROM phase2.flow_wait WHERE run_id=:r"), {"r": run_id}).mappings().all()
        wait_by_node = {w["node_id"]: dict(w) for w in waits}
        for node_id, wait in wait_by_node.items():
            if wait["status"] == "approved" and node_id not in outputs:
                outputs[node_id] = {"decision": "approved",
                                    "reports": list(state.get("reports", []))}
        jobs = conn.execute(text(
            "SELECT node_id, unit_key, status, result FROM phase2.flow_job WHERE run_id=:r"),
            {"r": run_id}).mappings().all()
        active_nodes = {j["node_id"] for j in jobs if j["status"] in ("queued", "running")}
        failed_nodes = {j["node_id"] for j in jobs if j["status"] == "failed"}
        done_jobs = [dict(j) for j in jobs if j["status"] == "done"]

        # 作业表是已落库结果的来源，重启后不可把 done 当作未调度。
        fanout = {n['id'] for n in graph['nodes'] if n.get('fan_out') == 'units'}
        for job in done_jobs:
            nid = job['node_id']
            if nid in fanout:
                state.setdefault('fanout_results', {}).setdefault(nid, {})[job['unit_key']] = job['result']
            else:
                outputs.setdefault(nid, job['result'])

        # fan-out 汇合：所有单元 done 且只汇合一次
        for node in graph["nodes"]:
            if node.get("fan_out") != "units" or node["id"] in outputs:
                continue
            unit_keys = {u["unit_key"] for u in (outputs.get("plan_assignment") or {}).get("units", [])}
            done_by_unit = {j["unit_key"]: j["result"] for j in done_jobs
                            if j["node_id"] == node["id"]}
            if unit_keys and unit_keys <= set(done_by_unit) and not state.get("joined"):
                merged = conn.execute(text(
                    "UPDATE phase2.flow_run SET joined_at=now() "
                    "WHERE run_id=:r AND joined_at IS NULL RETURNING joined_at"
                ), {"r": run_id}).scalar_one_or_none()
                if merged is not None:
                    state["joined"] = True
                    outputs[node["id"]] = {"units": done_by_unit}

        input_edges: dict[str, list[dict]] = defaultdict(list)
        for edge in graph["edges"]:
            input_edges[edge["to"]].append(edge)

        for node in graph["nodes"]:
            nid = node["id"]
            if nid in outputs or nid in active_nodes or nid in failed_nodes:
                continue
            if node["type"] == "HUMAN" and nid in wait_by_node:
                continue
            incoming = input_edges.get(nid, [])
            if incoming:
                present = [edge for edge in incoming if edge["from"] in outputs]
                if not present:
                    continue
                fired = [edge for edge in present
                         if evaluate_condition(edge.get("condition"), outputs[edge["from"]])]
                if node.get("join") == "all":
                    if len(present) != len(incoming) or len(fired) != len(incoming):
                        continue
                elif not fired:
                    continue
            if node["type"] == "HUMAN":
                kind = (node.get("params") or {}).get("kind") or "human"
                ensure_wait(db, run_id, nid, kind, {"node": node})
                continue
            if node["type"] == "AGENT" and node.get("fan_out") == "units":
                plan = outputs.get("plan_assignment") or {}
                for unit in plan.get("units", []):
                    queue.enqueue(
                        run_id=run_id, node_id=nid, unit_key=unit["unit_key"],
                        payload=dict(unit),
                        idempotency_key=make_idempotency_key(
                            run["tenant_id"], unit["task_version"], unit["unit_key"],
                            event_id=run['event_id'], task_id=outputs['ensure_task']['task_id'],
                            node_id=nid),
                        agent_code=unit["agent"], topic_no=unit["topic_no"],
                        analyst_id=unit["analyst_id"], task_version=unit["task_version"])
                continue
            queue.enqueue(
                run_id=run_id, node_id=nid, unit_key=f"node:{nid}", payload={},
                idempotency_key=make_idempotency_key(
                    run["tenant_id"], "", f"node:{nid}", "NODE"))

        wait_pending = conn.execute(text(
            "SELECT count(*) FROM phase2.flow_wait WHERE run_id=:r AND status='pending'"
        ), {"r": run_id}).scalar_one() > 0
        in_flight = conn.execute(text(
            "SELECT count(*) FROM phase2.flow_job "
            "WHERE run_id=:r AND status IN ('queued','running')"), {"r": run_id}).scalar_one()
        failed = conn.execute(text(
            "SELECT count(*) FROM phase2.flow_job WHERE run_id=:r AND status='failed'"
        ), {"r": run_id}).scalar_one()
        handoff = None
        for out in outputs.values():
            if isinstance(out, dict) and out.get("handoff_status"):
                handoff = out["handoff_status"]
        if wait_pending:
            status = "waiting"
        elif in_flight:
            status = "running"
        elif failed:
            status = "failed"
        else:
            status = "completed"
        conn.execute(text("""
            UPDATE phase2.flow_run SET state=CAST(:state AS jsonb), status=:status,
                handoff_status=COALESCE(:handoff, handoff_status), updated_at=now()
            WHERE run_id=:r
        """), {"state": json.dumps(state, ensure_ascii=False), "status": status,
               "handoff": handoff, "r": run_id})
        return status


def on_job_done(db: Db, config: AppConfig, job: Job, result: dict) -> None:
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT state, snapshot FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"),
            {"r": job.run_id}).mappings().first()
        if run is None:
            return
        state = dict(run["state"] or {})
        outputs = state.setdefault("outputs", {})
        graph = run["snapshot"]["graph"]
        node = next((n for n in graph["nodes"] if n["id"] == job.node_id), None)
        if node is not None and node.get("fan_out") == "units":
            state.setdefault("fanout_results", {}).setdefault(job.node_id, {})[job.unit_key] = result
        else:
            outputs[job.node_id] = result
        conn.execute(text(
            "UPDATE phase2.flow_run SET state=CAST(:s AS jsonb), updated_at=now() "
            "WHERE run_id=:r"), {"s": json.dumps(state, ensure_ascii=False), "r": job.run_id})
    advance_run(db, config, job.run_id)
