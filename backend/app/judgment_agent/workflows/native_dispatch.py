"""Build bounded native Parallel batches from an already frozen assignment."""
import json
from copy import deepcopy

from agno.workflow import HumanReview, Parallel, Step, StepOutput, Workflow
from pydantic import BaseModel

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.validators.contracts import validate_node_output
from judgment_agent.validators.mapping import check_write_fields
from judgment_agent.workflows.rules import RuleFailure


def analysis_dispatch(ctx, contract, specs, create, lookup, limit, user_id):
    """Lookup returns None only for confirmed absence; failures must raise."""
    from judgment_agent.workflows.native_rules import output

    if not callable(lookup) or limit is None or ctx.sink is None:
        raise RuleFailure('缺少回执查询、业务服务或共享并发许可')
    versions = {k: v['version'] for k, v in specs.items() if v['schema'] == 'analysis'}

    async def dispatch(step_input):
        task = output(step_input, 'ensure_task')
        baseline = output(step_input, 'read_baseline')['baseline']
        scope = {k: task[k] for k in ('task_id', 'business_version')}
        if not all(scope.values()) or not baseline:
            raise RuleFailure('缺少任务身份或底数')
        checked = {}

        def identity(unit):
            if unit['task_version'] != scope['business_version']:
                raise RuleFailure('分派版本不符')
            target = dict(scope, unit_key=unit['unit_key'])
            key = snapshot_digest(dict(target, tenant_id=ctx.tenant_id, object_type='task', operation='WRITE_ANALYSIS'))
            return key, target

        def validate(receipt, key, target, unit):
            if not isinstance(receipt, dict) or any(receipt.get(k) != v for k, v in dict(target, receipt_id=key).items()):
                raise RuleFailure('回执身份或版本不符')
            fields = receipt.get('fields')
            check_write_fields(fields)
            if any(fields.get(k) != unit[k] for k in ('topic_no', 'analyst_id')) or not fields.get('summary', '').strip():
                raise RuleFailure('回执内容与分析单元不符')
            return snapshot_digest(fields)

        async def verified(unit):
            key, target = identity(unit)
            receipt = lookup(key)
            form = ctx.sink.read_form(**scope)
            if any(form.get(k) != v for k, v in scope.items()):
                raise RuleFailure('回读任务或版本不符')
            results = form.get('groups', {}).get('analyst_results')
            code = unit['unit_key']
            if not isinstance(results, dict):
                raise RuleFailure('回读状态不明')
            if receipt is None and code not in results and code not in checked:
                return False
            if receipt is None:
                raise RuleFailure('业务结果缺少回执')
            digest = validate(receipt, key, target, unit)
            if checked.setdefault(code, digest) != digest or snapshot_digest(results.get(code)) != digest:
                raise RuleFailure('回执与独立回读不一致')
            return True

        async def analyze(unit):
            key, target = identity(unit)
            async with limit:
                if await verified(unit):
                    return
                agent = create(unit['agent'])
                payload = {'unit': unit, 'baseline': baseline, 'event': ctx.outputs.get('start', {}).get('event')}
                run = await agent.arun(json.dumps(payload, ensure_ascii=False), user_id=user_id, stream=False)
                if run.status.value.lower() != 'completed':
                    raise RuleFailure('分析师执行失败')
            raw = run.content
            answer = validate_node_output('analysis', raw.model_dump() if isinstance(raw, BaseModel) else raw)
            fields = answer['fields']
            trusted = {'topic_no': unit['topic_no'], 'analyst_id': unit['analyst_id'], 'summary': answer['summary']}
            if not trusted['summary'].strip() or any(fields.get(k, v) != v for k, v in trusted.items()):
                raise RuleFailure('分析内容为空或与分派身份冲突')
            fields = {**fields, **trusted}
            check_write_fields(fields)
            digest = snapshot_digest(fields)
            receipt = ctx.sink.write_analysis(**target, fields=fields, idempotency_key=key)
            if validate(receipt, key, target, unit) != digest:
                raise RuleFailure('提交内容与回执不一致')
            checked[unit['unit_key']] = digest

        execute = bind_dispatch(contract, versions=versions, verified=verified, analyze=analyze)
        result = await execute(step_input)
        result.content['field_digests'] = checked
        return result

    return dispatch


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

        return Step(name=f'unit_{index}', executor=execute, max_retries=0, human_review=HumanReview(on_error='fail'))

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
