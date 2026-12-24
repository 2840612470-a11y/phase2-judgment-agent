"""V1.4 configuration catalogue; no DDL or legacy ORM dependencies."""
from collections import defaultdict

from sqlalchemy import MetaData, Table

TABLES = ('model_credential', 'model', 'agent', 'agent_version', 'capability',
          'capability_version', 'orchestration', 'orchestration_node')
SLOTS = {'Step': (), 'Steps': ('steps',), 'Condition': ('steps', 'else_steps'),
         'Router': ('choices',), 'Parallel': ('steps',), 'Loop': ('steps',)}


def catalogue(engine):
    metadata = MetaData(schema='public')
    with engine.connect() as conn:
        return {name: Table(name, metadata, autoload_with=conn, resolve_fks=False) for name in TABLES}


def ordered(rows):
    by_id = {r['node_code']: r for r in rows}
    if not rows or len(by_id) != len(rows):
        raise ValueError('流程为空或节点重复')
    groups = defaultdict(dict)
    for r in rows:
        p, slot, pos = r['parent_code'], r['slot'], r['position']
        allowed = ('steps',) if p is None else SLOTS.get(by_id.get(p, {}).get('node_type'), ())
        if slot not in allowed or pos < 1 or pos in groups[p, slot] or r.get('node_type') not in SLOTS:
            raise ValueError('节点位置或类型不合法')
        groups[p, slot][pos] = r
    result = []

    def visit(parent, slot, depth):
        for _, row in sorted(groups[parent, slot].items()):
            result.append({**row, 'depth': depth})
            code = row['node_code']
            for child in SLOTS[row['node_type']]:
                if child != 'else_steps' and not groups[code, child]:
                    raise ValueError('缺少必选分支')
                visit(code, child, depth + 1)

    visit(None, 'steps', 0)
    if len(result) != len(rows):
        raise ValueError('存在环或不可达节点')
    return result


def preview(c):
    c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
    flow = c.execute("""SELECT flow_name,version,status FROM public.orchestration
        WHERE tenant_id='demo' AND flow_code='corn-judgment' AND version=4""").fetchone()
    if not flow:
        raise ValueError('尚未导入流程')
    nodes = ordered(c.execute("""SELECT tenant_id,flow_code,version,node_code,node_name,node_type,parent_code,slot,position,
      config,contract,remark FROM public.orchestration_node
      WHERE tenant_id='demo' AND flow_code='corn-judgment' AND version=4""").fetchall())
    people = c.execute("""SELECT a.id,a.name,a.enabled,v.version,v.status,v.model_ref
        FROM public.agent a LEFT JOIN LATERAL (SELECT version,status,model_ref FROM public.agent_version
        WHERE tenant_id=a.tenant_id AND agent_id=a.id ORDER BY (status='PUBLISHED') DESC,version DESC LIMIT 1) v ON true
        WHERE a.tenant_id='demo' AND a.agent_type='ANALYST' AND a.category_id='玉米' ORDER BY a.id""").fetchall()
    model = c.execute("""SELECT m.enabled,m.connection_status FROM public.model m
      JOIN public.model_credential k ON k.tenant_id=m.tenant_id AND k.id=m.credential_id
      WHERE m.tenant_id='demo' AND m.id='qwen3.6-plus' AND k.scope='SYSTEM'""").fetchone()
    blockers = []
    if not model:
        blockers.append('千问未配置')
    elif not model['enabled'] or model['connection_status'] != 'PASS':
        blockers.append('千问未启用或测试未通过')
    if flow['status'] != 'PUBLISHED':
        blockers.append('流程未发布')
    if not any(p['enabled'] and p['status'] == 'PUBLISHED' and p['model_ref'] for p in people):
        blockers.append('正式流程缺少已发布且启用、已绑定模型的分析师版本（专项试运行可用草稿）')
    return {'flow': flow, 'nodes': nodes, 'people': people, 'blockers': blockers}
