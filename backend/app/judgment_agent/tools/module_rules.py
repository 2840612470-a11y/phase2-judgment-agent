"""Resolve the authorized workflow scope with one Java batch read."""
import json
from dataclasses import dataclass

from judgment_agent.core.execution_policy import ExecutionPolicy


def authorized_bindings(nodes, grants):
    """Intersect node declarations with deployment grants before requesting rules."""
    result = {}
    for node in nodes:
        if node['node_type'] in ('Steps', 'Parallel'):
            continue
        binding = node['config'].get('binding')
        if not isinstance(binding, dict):
            raise ValueError('缺少节点绑定')
        source = _text(binding, 'source')
        if source == 'function' and 'module' not in binding:
            continue
        key = (_text(binding, 'module'), _text(binding, 'stage'))
        if grants.get(key) != source or source not in {'module_rule','analyst','function'}:
            raise ValueError('节点绑定未授权')
        result[key] = source
    return result


@dataclass(frozen=True)
class FrozenRule:
    snapshot_id: str
    version: str
    stage_json: str
    policy: ExecutionPolicy
    origins: tuple[tuple[str, str], ...]


def _text(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'规则字段 {key} 缺失或无效')
    return value


def _unique(rows, key, expected):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f'{key} 清单无效')
    by_key = {_text(row, key): row for row in rows}
    if len(by_key) != len(rows) or set(by_key) != set(expected):
        raise ValueError(f'{key} 重复或与请求范围不符')
    return by_key


def resolve_rules(fetch, request, *, tenant, category, keys, authorized, ceilings=None):
    """keys comes from the selected tree, not from client-supplied module names."""
    groups = {}
    for module, stage in keys:
        if authorized.get((module, stage)) not in ('module_rule', 'analyst', 'function'):
            raise ValueError('未授权模块或阶段')
        groups.setdefault(module, set()).add(stage)
    if not groups or not tenant or not category:
        raise ValueError('缺少可信规则范围')
    body = {k: _text(request, k) for k in ('request_id', 'flow_code', 'event_id', 'business_version')}
    identity = dict(tenant_id=tenant, category_id=category, event_id=body['event_id'],
                    business_version=body['business_version'])
    body['scopes'] = [dict(module=m, stages=sorted(groups[m])) for m in sorted(groups)]
    data = fetch(body)
    if not isinstance(data, dict) or any(data.get(k) != v for k, v in identity.items()):
        raise ValueError('规则身份与当前业务对象不符')
    snapshot = _text(data, 'snapshot_id')
    result = {}
    for module, group in _unique(data.get('modules'), 'module', groups).items():
        version = _text(group, 'version')
        if group.get('snapshot_id', snapshot) != snapshot:
            raise ValueError('模块快照不一致')
        for stage, row in _unique(group.get('stages'), 'stage', groups[module]).items():
            if row.get('snapshot_id', snapshot) != snapshot or row.get('version', version) != version:
                raise ValueError('阶段快照或版本不一致')
            source = authorized[module, stage]
            if 'source' in row and row['source'] != source:
                raise ValueError('规则来源与授权绑定不一致')
            if source == 'analyst' and 'model_ref' in row:
                raise ValueError('模块不得覆盖分析师模型')
            if source == 'module_rule':
                if 'agent_ref' in row:
                    ref = row['agent_ref']
                    if ('resources' in row or not isinstance(ref, dict) or set(ref) != {'id','version'}
                            or type(ref['version']) is not int or ref['version'] < 1):
                        raise ValueError('Agent 引用冲突或版本无效')
                    _text(ref, 'id')
                else:
                    _text(row, 'model_ref')
            policy, origins = ExecutionPolicy.resolve(group.get('execution_policy', {}),
                row.get('execution_policy', {}), fixed={}, ceilings={} if ceilings is None else ceilings)
            result[module, stage] = FrozenRule(snapshot, version,
                json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False), policy, origins)
    return result
