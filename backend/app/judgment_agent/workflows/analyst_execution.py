"""Two native parallel rounds for a single preview. No business writes."""
import asyncio
from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from judgment_agent.workflows.native_dispatch import dispatch_plan


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)


class Claim(Strict):
    topic: str = Field(pattern=r'^Q[1-9][0-9]*$')
    data: list[str]


class Report(Strict):
    claims: list[Claim]
    reason: str


class Answer(Strict):
    status: Literal['已输出', '无贡献']
    summary: str = Field(min_length=1)
    references: list[str]


def freeze_plan(reports, topics, plugins, indicators):
    if set(reports) != set(plugins):
        raise ValueError('报到身份不一致')
    units, skipped = [], []
    for role, raw in reports.items():
        report = Report.model_validate(raw)
        if not report.claims and len(report.reason) < 20:
            raise ValueError('不参与理由不足20字')
        seen = set()
        for claim in report.claims:
            if claim.topic not in topics or claim.topic in seen:
                raise ValueError('认领题号未知或重复')
            seen.add(claim.topic)
            if len(set(claim.data)) != len(claim.data) or not set(claim.data) <= indicators:
                raise ValueError('数据项无效')
            unit = {'unit_key': f'{role}:{claim.topic}', 'analyst': role, **claim.model_dump()}
            if claim.data and plugins[role] is not True:
                skipped.append({**unit, 'status': '未安排', 'reason': '未授权取数插件'})
            else:
                units.append(unit)
    return {'units': units, 'skipped': skipped}


async def parallel(items, call):
    results = {}

    async def checked(item):
        return item['unit_key'] in results

    errors = {}

    async def run(item):
        key = item['unit_key']
        try:
            results[key] = await call(item)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
            errors[key] = type(exc).__name__
            results[key] = None

    await dispatch_plan({'units': items}, batch_size=4, verified=checked, analyze=run)
    if errors:
        raise ValueError('并行调用失败: ' + ', '.join(f'{k} ({v})' for k, v in errors.items()))
    return {i['unit_key']: results[i['unit_key']] for i in items}


async def collect_reports(plugins, topics, indicators, invoke):
    if not plugins or not topics:
        raise ValueError('缺少候选分析师或题目')
    shared = {'topics': topics, 'indicators': indicators}

    async def report(item):
        async with asyncio.timeout(30):
            raw = await invoke('report', item['unit_key'], deepcopy(shared))
            return Report.model_validate(raw).model_dump()

    reports = await parallel([{'unit_key': role} for role in plugins], report)
    plan = freeze_plan(reports, set(topics), plugins, {x['code'] for x in indicators})
    return {'reports': reports, 'plan': plan}


async def rounds(plugins, topics, indicators, invoke, *, on_plan=None):
    collected = await collect_reports(plugins, topics, indicators, invoke)
    if on_plan:
        await on_plan(deepcopy(collected['reports']), deepcopy(collected['plan']))
    return await execute_plan(topics, invoke, **collected)


async def execute_plan(topics, invoke, *, reports, plan, persist=None):
    if not plan['units']:
        raise ValueError('无可执行认领，禁止汇合')

    async def analyze(unit):
        async with asyncio.timeout(120):
            raw = await invoke('analysis', unit['analyst'], {**unit, 'question': topics[unit['topic']]})
        answer = Answer.model_validate(raw)
        if answer.status == '无贡献' and len(answer.summary) < 20:
            raise ValueError('无贡献理由不足20字')
        if answer.status == '已输出' and not answer.references:
            raise ValueError('缺少引用')
        if persist:
            await persist(unit, answer.model_dump())
        return answer.model_dump()

    results = await parallel(plan['units'], analyze)
    return {'reports': reports, 'plan': plan, 'results': results}
