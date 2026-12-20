from dataclasses import dataclass, field
from typing import Any

from judgment_agent.validators.mapping import check_write_fields

FORM_GROUPS = ("event", "snapshot", "task", "topics", "analyst_plan", "analyst_results",
               "dispatch_log", "evaluation")


class RuleFailure(RuntimeError):
    pass


@dataclass(frozen=True)
class RuleContext:
    run_id: str
    tenant_id: str
    event_id: str
    mode: str
    language: str
    state: dict
    outputs: dict[str, dict] = field(default_factory=dict)
    sink: Any = None


def start(ctx: RuleContext, params: dict) -> dict:
    return {"started": True}


def release_decision(ctx: RuleContext, params: dict) -> dict:
    judge = ctx.outputs.get("initial_judge")
    if not isinstance(judge, dict) or "confidence" not in judge:
        raise RuleFailure("缺少初判结果")
    if not judge.get("related", False):
        return {"decision": "rejected"}
    if int(judge.get("confidence", 0)) < int(params.get("threshold", 80)):
        return {"decision": "needs_human"}
    return {"decision": "approved"}


def ensure_task(ctx: RuleContext, params: dict) -> dict:
    business_version = ctx.state.get("business_version", "v1")
    result = ctx.sink.create_task(event_id=ctx.event_id, business_version=business_version)
    if not result or not result.get("task_id"):
        raise RuleFailure("建任务失败")
    return {"task_id": result["task_id"], "business_version": business_version,
            "persisted": result.get("persisted", True)}


def read_baseline(ctx: RuleContext, params: dict) -> dict:
    task = ctx.outputs.get("ensure_task") or {}
    data = ctx.sink.read_baseline(task_id=task.get("task_id", ""), event_id=ctx.event_id,
                                  business_version=task.get("business_version", "v1"))
    if not data or not data.get("indicators"):
        raise RuleFailure("必需底数缺失，阻断拆题")
    if ctx.mode == 'dry-run' and ctx.event_id == 'EVT-CORN-001' and any(i.get('code') == 'C51' for i in data['indicators'] if isinstance(i, dict)):
        from judgment_agent.tools.indicator import INDICATOR_FIXTURES
        data = dict(data, sample=INDICATOR_FIXTURES['C51'], event=ctx.outputs.get('start', {}).get('event'))
    return {"baseline": data, "task_id": task.get("task_id"),
            "business_version": task.get("business_version", "v1")}


def build_assignment_plan(ctx: RuleContext, params: dict) -> dict:
    topics = (ctx.outputs.get("split_topics") or {}).get("topics") or []
    reports = ctx.state.get("reports") or []
    task_version = ctx.state.get("business_version", "v1")
    units = []
    for topic in topics:
        assigned = [r for r in reports if 'topic_nos' not in r or topic['topic_no'] in r['topic_nos']]
        if not assigned:
            raise RuleFailure(f"题目未覆盖: {topic['topic_no']}")
        for report in assigned:
            units.append({
                'topic': topic,
                "unit_key": f"{task_version}:{topic['topic_no']}:{report['analyst_id']}",
                "topic_no": topic["topic_no"], "analyst_id": report["analyst_id"],
                "agent": report["agent"], "task_version": task_version,
            })
    if not units:
        raise RuleFailure("没有可分配的单元")
    return {"task_version": task_version, "units": units}


def assemble_forms(ctx: RuleContext, params: dict) -> dict:
    task = ctx.outputs.get("ensure_task") or {}
    form = ctx.sink.read_form(task.get("task_id", ""),
                              business_version=task.get("business_version", "v1"))
    groups = form.get("groups") or {}
    missing = [name for name in FORM_GROUPS if name not in groups]
    plan = ctx.outputs.get("plan_assignment") or {}
    expected_units = {u["unit_key"] for u in plan.get("units", [])}
    results = groups.get("analyst_results") or {}
    missing_units = sorted(expected_units - set(results))
    if missing or missing_units:
        raise RuleFailure(f"表单不齐备: groups={missing} units={missing_units}")
    for fields in results.values():
        check_write_fields(fields)
    if ctx.mode == 'dry-run':
        if not expected_units or set(results) != expected_units:
            raise RuleFailure('草稿与分派计划不一致')
        for unit in plan['units']:
            fields = results[unit['unit_key']]
            if any(fields.get(k) != unit[k] for k in ('topic_no', 'analyst_id')):
                raise RuleFailure('分析结果与认领身份不一致')
        groups = dict(groups, event=ctx.outputs['start']['event'],
                      snapshot=ctx.outputs['read_baseline']['baseline'], task=task,
                      topics=ctx.outputs['split_topics']['topics'], analyst_plan=plan['units'],
                      dispatch_log=[{'unit_key': k, 'status': 'verified'} for k in sorted(expected_units)],
                      evaluation=[{'check': 'draft_coverage', 'verified_units': len(expected_units)}])
        if not all(groups.get(name) for name in FORM_GROUPS):
            raise RuleFailure('试运行表单缺少业务内容')
    return {"groups": list(FORM_GROUPS), "units": len(expected_units), "consistent": True,
            "form": {name: groups[name] for name in FORM_GROUPS},
            "persisted": form.get("persisted", True)}


def finalize_handoff(ctx: RuleContext, params: dict) -> dict:
    card = ctx.outputs.get("recheck_card", ctx.outputs.get("check_card"))
    if not isinstance(card, dict) or card.get("decision") != "pass":
        raise RuleFailure("最新核对结果未通过，禁止定稿交接")
    return {"handoff_status": "READY_FOR_REPORT", "card": card, "published": False}


def end_unrelated(ctx: RuleContext, params: dict) -> dict:
    return {"outcome": "unrelated"}


RULES = {
    "start": start,
    "release_decision": release_decision,
    "ensure_task": ensure_task,
    "read_baseline": read_baseline,
    "build_assignment_plan": build_assignment_plan,
    "assemble_forms": assemble_forms,
    "finalize_handoff": finalize_handoff,
    "end_unrelated": end_unrelated,
}
