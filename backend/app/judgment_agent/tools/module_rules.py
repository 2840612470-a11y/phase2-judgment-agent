"""Resolve the authorized workflow scope with one Java batch read."""
import json
from dataclasses import dataclass

from judgment_agent.core.execution_policy import ExecutionPolicy

STAGES = {
    'event_library': {'event_judge', 'graph_path', 'initial_judge', 'release'},
    'judgment_task': {'baseline', 'split_topics', 'report', 'assignment', 'analysis', 'handoff'},
    'cross_judgment': {'cross_review', 'check_card', 'revise_card', 'finalize_handoff'},
}
SINGLE = {'initial_judge', 'split_topics', 'report', 'cross_review', 'check_card', 'revise_card'}
FUNCTIONS = {'release', 'baseline', 'assignment', 'handoff', 'finalize_handoff'}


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


def resolve_rules(fetch, request, *, tenant, category, keys, ceilings=None):
    """keys comes from the selected tree, not from client-supplied module names."""
    groups = {}
    for module, stage in keys:
        if stage not in STAGES.get(module, set()):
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
            if stage in {'report', 'analysis'}:
                if 'model_ref' in row:
                    raise ValueError('模块不得覆盖分析师模型')
            elif stage not in FUNCTIONS:
                _text(row, 'model_ref')
            fixed = {'max_retries': 2} if module == 'event_library' else {}
            if stage in SINGLE:
                fixed['max_model_calls'] = 1
                fixed['max_tool_calls'] = 0
            if stage == 'baseline':
                fixed['max_retries'] = 0
            if module == 'event_library' and isinstance(group.get('execution_policy'), dict):
                if group['execution_policy'].get('max_retries', 2) != 2:
                    raise ValueError('事件库重试约束冲突')
            policy, origins = ExecutionPolicy.resolve(group.get('execution_policy', {}),
                row.get('execution_policy', {}), fixed=fixed, ceilings={} if ceilings is None else ceilings)
            result[module, stage] = FrozenRule(snapshot, version,
                json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False), policy, origins)
    return result
