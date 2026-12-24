"""Resolve published, explicitly authorized resources inside the caller's transaction."""
import re
from copy import deepcopy

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.skills.resolver import SKILL_KEY


_AGENT = '''SELECT a.tenant_id,a.id,a.agent_type,a.category_id,a.enabled,v.version,v.status,
                   v.resources,v.persona,v.work_method,v.model_ref
            FROM public.agent a JOIN public.agent_version v
              ON v.tenant_id=a.tenant_id AND v.agent_id=a.id
            WHERE a.tenant_id=%s AND a.id=%s AND v.version=%s'''
_RESOURCE = '''SELECT p.tenant_id,p.id,p.category_id,p.enabled,p.kind,p.module,
                      v.version,v.status,v.config
               FROM public.capability p JOIN public.capability_version v
                 ON v.tenant_id=p.tenant_id AND v.capability_id=p.id
               WHERE p.tenant_id=%s AND p.id=%s AND v.version=%s'''


def freeze_resources(conn, stage, *, tenant, category, module, permitted, allowed_agents=frozenset()):
    if not all(isinstance(s, str) and s.strip() for s in (tenant, category, module)):
        raise ValueError('缺少可信资源范围')
    if not isinstance(stage, dict) or ('resources' in stage) == ('agent_ref' in stage):
        raise ValueError('阶段须明确且仅选择一个资源来源')

    def load(sql, ref, grants):
        if not isinstance(ref, dict) or set(ref) != {'id', 'version'}:
            raise ValueError('引用必须包含 id 和 version')
        key, version = ref['id'], ref['version']
        if (not isinstance(key, str) or not key.strip() or type(version) is not int or version < 1
                or not isinstance(grants, (set, frozenset)) or key not in grants):
            raise ValueError('引用无效或未授权')
        row = conn.execute(sql, (tenant, key, version)).fetchone()
        if (not row or row['tenant_id'] != tenant or row['id'] != key or row['version'] != version
                or row['enabled'] is not True or row['status'] != 'PUBLISHED'
                or row['category_id'] not in (None, category)):
            raise ValueError('未找到可用的已发布版本')
        return row

    agent = load(_AGENT, stage['agent_ref'], allowed_agents) if 'agent_ref' in stage else None
    refs = (agent or stage)['resources']
    if not isinstance(refs, list) or not refs:
        raise ValueError('缺少资源清单')
    items, seen, skills = [], set(), set()
    for ref in refs:
        row = load(_RESOURCE, ref, permitted)
        kind, cfg = row['kind'], row['config']
        if row['module'] != module or row['id'] in seen or kind not in ('PROMPT', 'PLUGIN', 'SKILL'):
            raise ValueError('能力所属模块、类型或唯一性不符')
        seen.add(row['id'])
        if not isinstance(cfg, dict) or not cfg:
            raise ValueError('能力配置缺失')
        if kind == 'PROMPT' and (not isinstance(cfg.get('instructions'), str) or not cfg['instructions'].strip()):
            raise ValueError('Prompt 正文缺失')
        if kind == 'SKILL':
            key, digest = cfg.get('key'), cfg.get('digest')
            if (not isinstance(key, str) or not SKILL_KEY.fullmatch(key) or key in skills
                    or not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest)):
                raise ValueError('Skill 标识或摘要无效')
            skills.add(key)
        items.append(dict(**ref, kind=kind, config=deepcopy(cfg), digest=snapshot_digest(cfg)))
    result = dict(tenant_id=tenant, category_id=category, module=module, resources=items,
                  agent={k:deepcopy(agent[k]) for k in ('id','version','agent_type','persona','work_method','model_ref')} if agent else None)
    result['digest'] = snapshot_digest(result)
    return result


def restore_resources(conn, frozen, expected_digest, **scope):
    """Use the job's trusted digest and current grants, never a new stage selection."""
    data = deepcopy(frozen)
    if (not isinstance(data, dict) or data.pop('digest', None) != expected_digest
            or snapshot_digest(data) != expected_digest):
        raise ValueError('冻结资源摘要不符')
    if any(data[field] != scope[arg] for field, arg in (
            ('tenant_id', 'tenant'), ('category_id', 'category'), ('module', 'module'))):
        raise ValueError('恢复资源范围不符')

    def ref(item):
        return {'id': item['id'], 'version': item['version']}

    stage = ({'agent_ref': ref(data['agent'])} if data['agent'] is not None else
             {'resources': [ref(item) for item in data['resources']]})
    current = freeze_resources(conn, stage, **scope)
    if current['digest'] != expected_digest:
        raise ValueError('原版本资源内容已漂移')
    return current


def restore_and_mount(conn, frozen, expected_digest, *, allowed_skills, root=None, **scope):
    """Resolve current grants before exposing any skill content to an Agent."""
    from judgment_agent.skills.resolver import mount_skills

    current = restore_resources(conn, frozen, expected_digest, **scope)
    pins = {}
    for row in current['resources']:
        if row['kind'] == 'SKILL':
            cfg = row['config']
            if set(cfg) != {'key', 'digest'}:
                raise ValueError('未支持的 Skill 配置或依赖')
            pins[cfg['key']] = cfg['digest']
    return current, mount_skills(pins, allowed=allowed_skills, root=root)
