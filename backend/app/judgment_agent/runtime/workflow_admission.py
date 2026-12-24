"""Freeze authorized plans before scheduling; deployment provides trusted Java and model adapters."""
import json
from copy import deepcopy

from judgment_agent.agents.resource_bindings import freeze_resources
from judgment_agent.tools.module_rules import authorized_bindings, resolve_rules
from judgment_agent.workflows.event_contract import validate_tree


def check_tools(required, names, policy):
    if (not isinstance(required, list) or not all(isinstance(k, str) and k.strip() for k in required)
            or len(set(required)) != len(required) or not set(required).issubset(names)):
        raise ValueError('必需工具未授权、重复或未挂载')
    if required and (len(required) > policy.max_tool_calls or policy.max_model_calls < 2
                     or len(required) + 2 > policy.max_steps):
        raise ValueError('预算不足以取得必需工具证据并完成回答')


def plugin_tools(services, snap, node, bundle, required, policy):
    plugins = [r for r in bundle['resources'] if r['kind'] == 'PLUGIN']
    tools = services.tools(snap, node, plugins) if plugins else []
    names = [getattr(tool, 'name', None) or getattr(tool, '__name__', None) for tool in tools]
    if not all(isinstance(k, str) and k.strip() for k in names) or len(set(names)) != len(names):
        raise ValueError('工具名称缺失或重复')
    check_tools(required, names, policy)
    return tools, sorted(names)


def freeze_workflow(conn, request, rows, category, services):
    tenant = services.tenant_id
    snap = dict(request=deepcopy(request), tree=deepcopy(rows), tenant_id=tenant, category_id=category,
                flow_code=request['flow_code'], flow_version=request['version'], plans={})
    nodes, _, _ = validate_tree(snap['tree'])
    for node in nodes.values():
        config = node['config']
        if node['node_type'] in ('Steps', 'Parallel'):
            if config != {}:
                raise ValueError('不支持的容器配置')
            continue
        if not isinstance(config, dict) or 'binding' not in config or set(config) - {'binding', 'stop'}:
            raise ValueError('缺少绑定或含不支持的旧配置')
        if 'stop' in config and (config['stop'] is not True or node['node_type'] != 'Step'
                                 or node['slot'] != 'choices' or not isinstance(config['binding'], dict)
                                 or config['binding'].get('source') != 'function'):
            raise ValueError('只允许受信路由叶子显式终止')
        binding = config['binding']
        if not isinstance(binding, dict) or set(binding) != {'module', 'stage', 'source'}:
            raise ValueError('必须提供可授权的完整绑定')
        if binding['source'] == 'analyst' and not callable(getattr(services, 'units', None)):
            raise ValueError('缺少受信分析单元来源')
        if node['node_type'] != 'Step' and binding['source'] != 'function':
            raise ValueError('控制节点需要受信函数绑定')
    keys = authorized_bindings(snap['tree'], services.binding_grants)
    rules = resolve_rules(services.batch_rules, request, tenant=tenant, category=category,
                          keys=keys, authorized=keys, ceilings=services.ceilings)
    for key, node in nodes.items():
        binding = node['config'].get('binding')
        if not binding:
            continue
        module = binding['module']
        rule = rules[module, binding['stage']]
        stage = json.loads(rule.stage_json)
        plan = dict(binding=binding, snapshot_id=rule.snapshot_id, version=rule.version,
                    policy=rule.policy.model_dump(), origins=dict(rule.origins))
        snap['plans'][key] = plan
        if binding['source'] == 'function':
            plan['write'] = stage.get('write', False)
            if type(plan['write']) is not bool or (plan['write'] and (
                    node['node_type'] != 'Step' or (module, binding['stage']) not in getattr(services,'write_grants',())
                    or not callable(getattr(services, 'writer', None)))):
                raise ValueError('写入未授权或缺少回执适配')
            callback = (services.function(snap, node, plan) if node['node_type'] == 'Step'
                        else services.decision(snap, node))
            if not callable(callback):
                raise ValueError('缺少受信函数')
            continue
        schema_id = stage.get('output_schema')
        schema = services.schemas.get(schema_id) if isinstance(schema_id, str) else None
        from judgment_agent.runtime.output_contract import OutputContract
        if not isinstance(schema, OutputContract) and (schema is None or schema.model_config.get('extra') != 'forbid'):
            raise ValueError('缺少受信严格输出协议')
        if 'agent_ref' in stage and 'model_ref' in stage:
            raise ValueError('禁止覆盖 Agent 模型')
        scope = services.grants(snap, node)
        if (scope['tenant'], scope['category'], scope['module']) != (tenant, category, module):
            raise ValueError('资源授权范围不一致')
        if binding['source'] == 'analyst':
            refs = stage.get('agent_refs')
            if (not isinstance(refs, list) or not refs or any(k in stage for k in ('agent_ref','resources','model_ref'))
                    or type(services.batch_size) is not int or not 1 <= services.batch_size <= 4):
                raise ValueError('分析师候选或部署并行限制无效')
            plan.update(candidates={}, batch_size=services.batch_size, output_schema=schema_id)
            for ref in refs:
                candidate = _freeze_candidate(conn, {'agent_ref':ref}, scope, snap, node, services,
                                              stage, rule, schema_id, 'ANALYST')
                if ref['id'] in plan['candidates']:
                    raise ValueError('重复候选身份')
                plan['candidates'][ref['id']] = candidate
        else:
            plan.update(_freeze_candidate(conn, stage, scope, snap, node, services, stage, rule, schema_id, 'GENERAL'))
    return snap


def _freeze_candidate(conn, selection, scope, snap, node, services, stage, rule, schema_id, expected_type):
        bundle = freeze_resources(conn, selection, tenant=scope['tenant'], category=scope['category'],
                                  module=scope['module'], permitted=scope['permitted'],
                                  allowed_agents=scope.get('allowed_agents', frozenset()))
        if bundle['agent'] and bundle['agent']['agent_type'] != expected_type:
            raise ValueError('身份类型不匹配')
        if not any(item['kind'] == 'PROMPT' for item in bundle['resources']):
            raise ValueError('缺少任务 Prompt')
        for item in bundle['resources']:
            if item['kind'] == 'SKILL' and item['config']['key'] not in scope['allowed_skills']:
                raise ValueError('Skill 未授权')
        ref = (bundle['agent'] or stage).get('model_ref')
        if not isinstance(ref, str) or not ref.strip():
            raise ValueError('缺少模型引用')
        pin = services.pin_model(conn, snap, ref)
        if (not isinstance(pin, dict) or set(pin) != {'id', 'model_id', 'revision', 'credential_revision'}
                or pin['id'] != ref or not isinstance(pin['model_id'], str) or not pin['model_id'].strip()
                or any(type(pin[k]) is not int or pin[k] < 1 for k in ('revision', 'credential_revision'))):
            raise ValueError('模型版本无效或含非引用字段')
        required = stage.get('required_tools', [])
        _, names = plugin_tools(services, snap, node, bundle, required, rule.policy)
        return dict(resources=bundle, model=pin, output_schema=schema_id,
                    required_tools=required, tool_names=names)


def load_workflow(conn, request, services):
    args = (services.tenant_id, request['flow_code'], request['version'])
    rows = conn.execute('''SELECT n.node_code,n.node_name,n.node_type,n.parent_code,n.slot,
                           n.position,n.config,n.contract FROM public.orchestration o
                           JOIN public.orchestration_node n USING (tenant_id,flow_code,version)
                           WHERE o.tenant_id=%s AND o.flow_code=%s AND o.version=%s
                           AND o.status='PUBLISHED' ORDER BY n.parent_code NULLS FIRST,n.slot,n.position
                           FOR SHARE OF o,n''', args).fetchall()
    if not rows:
        raise ValueError('未找到已发布的指定流程')
    category = services.authorize_request(request)
    if not isinstance(category, str) or not category.strip():
        raise ValueError('缺少授权品类')
    return freeze_workflow(conn, request, rows, category, services)
