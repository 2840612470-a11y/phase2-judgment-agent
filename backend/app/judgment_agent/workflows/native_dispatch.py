"""Build bounded native Parallel batches from an already frozen assignment."""
from copy import deepcopy

from agno.workflow import Parallel, Step, StepOutput, Workflow

from judgment_agent.workflows.rules import RuleFailure


def bind_dispatch(contract, *, versions, verified, analyze):
    from judgment_agent.workflows.native_rules import output

    candidates = deepcopy(contract.get('candidate_versions'))
    size = contract.get('batch_size')
    if not isinstance(candidates, dict) or not candidates or any(
        type(v) is not int or v < 1 or type(versions.get(k)) is not int or versions[k] != v
        for k, v in candidates.items()
    ):
        raise RuleFailure('候选分析师版本与冻结资源不符')

    async def dispatch(step_input):
        plan = deepcopy(output(step_input, 'plan_assignment'))
        for unit in plan['units']:
            if unit.get('agent') not in candidates:
                raise RuleFailure('分析师未授权')
            unit['agent_version'] = candidates[unit['agent']]
        return await dispatch_plan(plan, batch_size=size, verified=verified, analyze=analyze)

    return dispatch


async def dispatch_plan(plan, *, batch_size, verified, analyze):
    """verified: True for matching receipt + readback, False for known absent, else stop."""
    units = deepcopy(plan.get('units'))
    if type(batch_size) is not int or not 1 <= batch_size <= 4:
        raise RuleFailure('批次大小须在 1 至 4 之间')
    if not isinstance(units, list) or not units:
        raise RuleFailure('缺少分派计划')
    keys = set()
    for unit in units:
        key = unit.get('unit_key') if isinstance(unit, dict) else None
        if not isinstance(key, str) or not key.strip() or key in keys:
            raise RuleFailure('分析单元标识缺失或重复')
        keys.add(key)

    def branch(index, unit):
        async def execute(step_input):
            await analyze(deepcopy(unit))
            return StepOutput(content={'unit_key': unit['unit_key']})

        return Step(name=f'unit_{index}', executor=execute, max_retries=0)

    for start in range(0, len(units), batch_size):
        pending = []
        for index, unit in enumerate(units[start:start + batch_size], start):
            state = await verified(deepcopy(unit))
            if state is False:
                pending.append((index, unit))
            elif state is not True:
                raise RuleFailure('回执状态不明，禁止重算')
        if not pending:
            continue
        group = Parallel(*(branch(i, u) for i, u in pending), name=f'batch_{start}')
        child = Workflow(name=f'analysis_{start}', steps=[group], telemetry=False)
        result = await child.arun('analysis', stream=False)
        if result.status.value.lower() != 'completed':
            raise RuleFailure('分析子流程未完成')
        for _, unit in pending:
            if await verified(deepcopy(unit)) is not True:
                raise RuleFailure('回执或独立回读未通过')
    return StepOutput(content={'verified_units': len(units)})
