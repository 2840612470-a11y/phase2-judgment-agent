"""Dispatch only independently authorized units and verify external writes by receipt + readback."""
from copy import deepcopy

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.native_view import safe
from judgment_agent.workflows.native_dispatch import dispatch_plan


async def verified_write(scope, data, lookup, submit, read, *, resume=False):
    if set(scope) != {'tenant_id','event_id','business_version','module','stage','unit_key'} or not all(
            isinstance(x, str) and x.strip() for x in scope.values()):
        raise ValueError('缺少幂等身份')
    key, digest = snapshot_digest(scope), snapshot_digest(data)
    receipt = await lookup(key)
    if receipt == {'status':'absent'} and not resume:
        try:
            await submit(key, deepcopy(data))
        except (TimeoutError, OSError):
            pass
        receipt = await lookup(key)
    if (not isinstance(receipt, dict) or receipt.get('status') != 'committed'
            or receipt.get('receipt_id') != key or receipt.get('digest') != digest):
        raise ValueError('业务回执缺失、未确认或同键异参，禁止重发')
    actual = await read(key)
    if actual is None or snapshot_digest(actual) != digest:
        raise ValueError('业务回读与回执不一致')
    return dict(receipt_id=key, digest=digest, verified=True)


async def run_units(ledger, node, snap, plan, data, services, connect, invoke):
    from judgment_agent.agents.resource_bindings import restore_and_mount
    from judgment_agent.core.execution_policy import ExecutionPolicy
    from judgment_agent.runtime.bound_step import check_output
    from judgment_agent.runtime.workflow_admission import plugin_tools

    units = deepcopy(services.units(snap, node, plan, deepcopy(data)))
    if not isinstance(units, list) or not units or services.batch_size != plan['batch_size']:
        raise ValueError('空分工或并行限制变化')
    scope = services.grants(snap, node)
    if (scope['tenant'],scope['category'],scope['module']) != (
            snap['tenant_id'],snap['category_id'],plan['binding']['module']):
        raise ValueError('分析师授权范围变化')
    policy = ExecutionPolicy.model_validate(plan['policy'])
    code = node['node_code']
    ready, results = {}, {}
    for unit in units:
        if not isinstance(unit, dict) or set(unit) != {'unit_key','agent_ref','input'}:
            raise ValueError('分析单元字段不完整')
        key, ref = unit['unit_key'], unit['agent_ref']
        if (not isinstance(key,str) or not key.strip() or key in ready or not isinstance(ref,dict)
                or set(ref) != {'id','version'} or type(ref['version']) is not int
                or not isinstance(unit['input'],dict) or not isinstance(ref['id'],str)):
            raise ValueError('分析单元重复或身份异常')
        candidate = plan['candidates'].get(ref['id'])
        if not candidate or candidate['resources']['agent']['version'] != ref['version']:
            raise ValueError('分工不在冻结候选范围')
        bundle = candidate['resources']
        with connect() as conn:
            current, skills = restore_and_mount(conn, bundle, bundle['digest'], **scope)
        if current['agent']['agent_type'] != 'ANALYST' or current['agent']['model_ref'] != candidate['model']['id']:
            raise ValueError('分析师类型或模型冲突')
        tools, names = plugin_tools(services, snap, node, current, candidate['required_tools'], policy)
        if names != candidate['tool_names']:
            raise ValueError('分析师工具范围变化')
        selected = {k:v for k,v in plan.items() if k != 'candidates'} | candidate
        decision = services.validate(snap, node, selected)
        if not callable(decision):
            raise ValueError('未接入单元校验')
        ready[key] = (selected, current, skills, tools, decision)
    with ledger.edit() as state:
        parent = state['steps'][code]
        if parent.setdefault('units_digest', snapshot_digest(units)) != snapshot_digest(units):
            raise ValueError('分工快照变化')
        parent['units'] = [dict(unit_key=u['unit_key'], agent_ref=u['agent_ref'], step=identity(code,u)) for u in units]

    async def verified(unit):
        record = ledger.get()['steps'].get(identity(code,unit))
        if not record:
            return False
        if (record.get('status') != 'completed' or record.get('input_digest') != snapshot_digest(unit)
                or record.get('output_digest') != snapshot_digest(record.get('output'))):
            raise ValueError('分析单元未决或结果漂移')
        results[unit['unit_key']] = record['output']
        return True

    async def analyze(unit):
        selected, current, skills, tools, decision = ready[unit['unit_key']]
        ident = identity(code,unit)
        model = services.model(snap, selected['model'])
        if model.get('model_id') != selected['model']['model_id']:
            raise ValueError('实际模型与分析师版本不符')
        with ledger.edit() as state:
            if ident in state['steps']:
                raise ValueError('分析单元已受理')
            state['steps'][ident] = dict(节点=ident, name=node['node_name'], status='running',
                input_digest=snapshot_digest(unit), input=safe(unit['input']), parent=code)
        def validate(raw, evidence, record):
            return check_output(raw, selected, services.schemas, evidence, decision, record)
        result = await invoke(ledger=ledger, code=ident, policy=policy.model_copy(update={'max_retries':0}), **model,
            instructions=services.prompt(current,selected,unit['input']), data=unit['input'],
            tools=tools, skills=skills, mounts=dict(agent=unit['agent_ref'], model=selected['model'],
            resources=[{k:r[k] for k in ('id','version','kind','digest')} for r in current['resources']]),
            validate=validate)
        if safe(result) != result:
            raise ValueError('单元结果不可安全持久化')
        with ledger.edit() as state:
            state['steps'][ident].update(status='completed',output=result,output_digest=snapshot_digest(result))
    await dispatch_plan({'units':units},batch_size=plan['batch_size'],verified=verified,analyze=analyze)
    if set(results) != set(ready):
        raise ValueError('分析单元缺失')
    return results


def identity(code, unit):
    return 'unit:' + snapshot_digest([code, unit['unit_key']])
