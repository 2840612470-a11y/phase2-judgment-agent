from copy import deepcopy

from agno.registry import Registry
from agno.workflow import Workflow

from judgment_agent.core.flow_graph import FlowGraphError
from judgment_agent.core.snapshot import snapshot_digest


def assemble_native(snapshot, expected_digest, key, registry: Registry, db=None) -> Workflow:
    frozen = deepcopy(snapshot)
    if frozen['key'] != key or snapshot_digest(frozen) != expected_digest:
        raise FlowGraphError('流程身份或快照摘要不匹配')
    return Workflow.from_dict({
        'id': expected_digest, 'name': key['flow_code'], 'steps': frozen['steps'],
        'telemetry': False, **frozen['options'],
    }, registry=registry, strict=True, db=db)


def freeze_agents(session, key, *, preview=False, prefix=None):
    """Freeze a pure Agent workflow, or a read-only draft prefix for integration testing."""
    from sqlalchemy import select

    from judgment_agent.core.flow_graph import native_tree
    from judgment_agent.core.tables import (
        agent_version,
        capability,
        capability_version,
        model,
        orchestration,
        orchestration_node,
    )
    from judgment_agent.skills.resolver import resolve_skill

    if set(key) != {'tenant_id', 'flow_code', 'version'} or (prefix is not None and not preview):
        raise FlowGraphError('流程身份或预览模式无效')
    tenant = key['tenant_id']
    header = session.execute(select(orchestration).filter_by(
        **key, format_version=2, status='draft' if preview else 'published').with_for_update(read=True)).mappings().one_or_none()
    if not header or header['options']:
        raise FlowGraphError('流程不可用或存在未适配选项')
    rows = list(session.execute(select(orchestration_node).filter_by(**key).with_for_update(read=True)).mappings())
    refs = {'agent_id': set()}
    for row in rows:
        for field in ('agent_id', 'executor_ref', 'selector', 'evaluator', 'end_condition'):
            if field in row['config']:
                refs.setdefault(field, set()).add(row['config'][field])
    # Reconstruct for integrity only. No callback from the database is registered here.
    graph = native_tree(key, rows, refs)
    if snapshot_digest({'key': key, 'options': {}, **graph}) != header['sha256']:
        raise FlowGraphError('编排摘要不匹配')
    if prefix is not None:
        if type(prefix) is not int or not 0 < prefix <= len(graph['steps']):
            raise FlowGraphError('预览范围无效')
        pending = graph['steps'][:prefix]
        codes = set()
        while pending:
            item = pending.pop()
            codes.add(item['name'])
            for slot in ('steps', 'choices', 'else_steps'):
                pending.extend(item.get(slot, []))
        rows = [row for row in rows if row['node_code'] in codes]
    from judgment_agent.workflows.native_rules import REFS

    trusted = REFS if tenant == 'demo' and key['flow_code'] == 'corn-judgment' else {}
    graph = native_tree(key, rows, {'agent_id': refs['agent_id'], **trusted})

    def resource(table, **fields):
        stmt = select(table).filter_by(tenant_id=tenant, **fields)
        if 'status' in table.c and not (table is agent_version and preview and 'version' in fields):
            stmt = stmt.where(table.c.status == 'published')
        if 'version' in table.c:
            stmt = stmt.order_by(table.c.version.desc()).limit(1)
        result = session.execute(stmt.with_for_update(read=True)).mappings().first()
        if not result or result.get('status', 'published') not in ('draft', 'published'):
            raise FlowGraphError(f'{table.name} 资源版本不可用')
        return result

    agents = {}
    bindings = []
    for row in rows:
        cfg = row['config']
        contract = graph['contracts'][row['node_code']]
        if cfg.get('agent_id'):
            bindings.append((cfg['agent_id'], contract.get('agent_version'), contract))
        if cfg.get('executor_ref') == 'dispatch_units':
            pins = contract.get('candidate_versions')
            if not isinstance(pins, dict) or not pins or contract.get('output_schema') != 'analysis':
                raise FlowGraphError('缺少候选分析师或分析契约')
            for role, version in pins.items():
                if not role or type(version) is not int or version < 1:
                    raise FlowGraphError('候选分析师版本无效')
                bindings.append((role, version, contract))
    for role, version, contract in bindings:
        agent = resource(agent_version, agent_code=role, **({'version': version} if version is not None else {}))
        selected = resource(model, code=agent['model_code'], version=agent['model_version'])
        if not selected['authorized']:
            raise FlowGraphError('模型已撤权')
        caps = []
        for binding in agent['capabilities']:
            code = binding if isinstance(binding, str) else binding['code']
            pin = {} if isinstance(binding, str) or 'version' not in binding else {'version': binding['version']}
            cap = resource(capability_version, capability_code=code, **pin)
            caps.append({'code': code, 'kind': resource(capability, code=code)['kind'],
                         'version': cap['version'], 'config': cap['config']})
        spec = {'version': agent['version'], 'instructions': agent['instructions'], 'skills': agent['skills'],
                'skill_digests': {s: snapshot_digest((resolve_skill(s) / 'SKILL.md').read_text(encoding='utf8'))
                                  for s in agent['skills']}, 'capabilities': caps,
                'schema': contract.get('output_schema'),
                'model': {k: selected[k] for k in ('code', 'version', 'model_id', 'authorized', 'provider',
                                                    'credential_ref', 'base_url_env')}}
        if agents.setdefault(role, spec) != spec:
            raise FlowGraphError('同名角色绑定冲突')
    return {'key': dict(key), 'options': {}, 'agents': agents, 'preview': preview, **graph}


def assemble_agents(frozen, digest, key, *, allowed_skills, allowed_tools, allow_offline_test=False,
                    rule_context=None, dispatch=None, approval=None, receipt_lookup=None, analysis_limit=None, **context):
    from judgment_agent.agents.factory import build_agent
    from judgment_agent.skills.resolver import resolve_skill
    from judgment_agent.validators.contracts import CONTRACTS

    if frozen['key'] != key or snapshot_digest(frozen) != digest:
        raise FlowGraphError('运行身份或摘要不符')
    frozen = deepcopy(frozen)
    agents = []
    static = set()
    pending = list(frozen['steps'])
    while pending:
        item = pending.pop()
        if 'agent_id' in item:
            static.add(item['agent_id'])
        for slot in ('steps', 'choices', 'else_steps'):
            pending.extend(item.get(slot, []))

    def create(role):
        spec = frozen['agents'][role]
        agent = build_agent(spec, tenant_id=key['tenant_id'], role=role, **context)
        agent.id = role
        if spec['schema']:
            agent.output_schema = CONTRACTS[spec['schema']]
        return agent

    for role, spec in frozen['agents'].items():
        if set(spec['skills']) - set(allowed_skills) or {c['code'] for c in spec['capabilities']} - set(allowed_tools):
            raise PermissionError('未授权资源')
        for skill, expected in spec['skill_digests'].items():
            if snapshot_digest((resolve_skill(skill) / 'SKILL.md').read_text(encoding='utf8')) != expected:
                raise FlowGraphError('Skill 内容已变化')
        if spec['model']['provider'] == 'offline' and not allow_offline_test:
            raise FlowGraphError('真实联调禁止离线模型')
        if spec['model'].get('authorized') is not True:
            raise FlowGraphError('模型已撤权')
        if spec['schema'] and spec['schema'] not in CONTRACTS:
            raise FlowGraphError('未注册输出契约')
        if role in static:
            agents.append(create(role))
    from judgment_agent.workflows.native_rules import bind_review, callbacks

    functions = []
    if rule_context is not None:
        if (key['tenant_id'] != 'demo' or key['flow_code'] != 'corn-judgment'
                or rule_context.tenant_id != key['tenant_id'] or rule_context.run_id != context['run_id']):
            raise FlowGraphError('业务上下文不符')
        if dispatch is None and 'analyst_units' in frozen['contracts']:
            from judgment_agent.workflows.native_dispatch import analysis_dispatch

            dispatch = analysis_dispatch(rule_context, frozen['contracts']['analyst_units'], frozen['agents'],
                                         create, receipt_lookup, analysis_limit, context['user_id'])
        functions = callbacks(rule_context, frozen['contracts'], dispatch=dispatch, approval=approval)
    workflow = assemble_native(frozen, digest, key, Registry(agents=agents, functions=functions))
    return bind_review(workflow, frozen['contracts']) if functions else workflow
