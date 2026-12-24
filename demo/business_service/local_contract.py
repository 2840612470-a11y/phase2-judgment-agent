"""Loopback-only integration check. Never mount on the live queue or return the event body."""
import json
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.flow_console import load
from judgment_agent.tools.business_http import BusinessHttpError, http_trace
from judgment_agent.tools.module_rules import authorized_bindings, resolve_rules
from judgment_agent.workflows.event_contract import validate_tree


def local_rules():
    return json.loads(Path(__file__).with_name('local_event_rules.json').read_bytes())


def module_nodes(rows, module):
    """Keep the configured module and its structural parents, never skip a foreign gate."""
    by_code = {row['node_code']: row for row in rows}
    keep = {code for code, row in by_code.items()
            if row['config'].get('binding', {}).get('module') == module}
    if not keep:
        raise ValueError('未找到授权模块')
    for code in tuple(keep):
        parent = by_code[code]['parent_code']
        while parent is not None and parent not in keep:
            row = by_code.get(parent)
            if not row or row['node_type'] not in ('Parallel', 'Steps'):
                raise ValueError('不能绕过其他模块的控制节点')
            keep.add(parent)
            parent = row['parent_code']
    return [row for row in rows if row['node_code'] in keep]


def batch(config, body, scope):
    scopes = body['scopes']
    if (body['flow_code'] != config['flow_code'] or len(scopes) != 1 or not isinstance(scopes[0], dict)
            or scopes[0].get('module') != config['module']):
        raise HTTPException(422)
    names = scopes[0].get('stages')
    if (not isinstance(names,list) or not names or not all(isinstance(k,str) and k in config['stages'] for k in names)
            or len(set(names)) != len(names)):
        raise HTTPException(422)
    rows = [dict(stage=k, **config['stages'][k]) for k in names]
    return dict(tenant_id=scope[0],category_id=config['category_id'],event_id=scope[1],business_version=scope[2],
                source='localhost',snapshot_id=snapshot_digest([scope,config]),modules=[dict(
                    module=config['module'],version=config['version'],execution_policy=config['execution_policy'],stages=rows)])


def evidence_status(connect, scope, kind, body):
    """Read archival coverage only. Missing snapshot keys are NOT successful data reads."""
    if body != dict(event_id=scope[1], version=scope[2], coverage=True) or kind not in ('history','market','graph'):
        raise HTTPException(422)
    with connect() as conn:
        row = conn.execute('''SELECT snapshot, event,
            (SELECT count(*) FROM public.judgment_wide h WHERE h.tenant_id=w.tenant_id
             AND h.event_id<>w.event_id AND h.event->>'variety'=w.event->>'variety'
             AND h.event->>'category'=w.event->>'category') AS others
            FROM public.judgment_wide w WHERE tenant_id=%s AND event_id=%s AND business_version=%s''', scope).fetchone()
    if not row or not isinstance(row['snapshot'], dict) or not isinstance(row['event'], dict):
        raise HTTPException(409)
    snapshot, event = row['snapshot'], row['event']
    if (snapshot.get('tenant_id'), snapshot.get('event_id'), snapshot.get('business_version')) != scope:
        raise HTTPException(409)
    if (event.get('tenant_id'), event.get('event_id'), event.get('version')) != scope:
        raise HTTPException(409)
    if kind == 'history':
        if not event.get('variety') or not event.get('category') or row['others']:
            raise HTTPException(409, '需配置历史候选筛选服务')
        status = 'no_other_archived_event'
    else:
        field = local_rules()['rehearsal']['snapshot_fields'][kind]
        if field in snapshot:
            raise HTTPException(409, '快照已有数据，需要对应数据适配器')
        status = 'not_in_snapshot'
    return dict(tenant_id=scope[0], event_id=scope[1], version=scope[2], kind=kind,
                status=status, event_digest=snapshot_digest(event), source='judgment_wide')


def install_check(app, connect):
    from demo.business_service.public_api import SCOPE
    client = app.state.business_client

    @app.get('/api/local-business/{code}/{version}/check')
    def check(code:str, version:int):
        config = local_rules()
        tenant, eid, business_version = SCOPE
        if code != config['flow_code'] or tenant != 'demo':
            raise HTTPException(404)
        trace = []
        token = http_trace.set(trace)
        try:
            with connect() as conn:
                flow = load(conn, code, version)
            if flow['latest'] != version:
                raise HTTPException(409, '仅检查当前版本')
            validate_tree(flow['nodes'])
            grants = {(config['module'],k):v['source'] for k,v in config['stages'].items()}
            rows = module_nodes(flow['nodes'], config['module'])
            validate_tree(rows)
            keys = authorized_bindings(rows,grants)
            if keys != grants:
                raise ValueError('阶段授权不一致')
            event = client.event_version(eid, business_version)
            if not isinstance(event,dict) or not event:
                raise ValueError('建档事件为空')
            request = dict(request_id=str(uuid4()),flow_code=code,event_id=eid,business_version=business_version)
            rules = resolve_rules(client.batch_rules,request,tenant=tenant,category=config['category_id'],
                                  keys=keys, authorized=grants)
            return dict(source='localhost',flow_code=code,version=version,status=flow['status'],
                        event_id=eid,business_version=business_version,event_source='judgment_wide',
                        nodes=len(flow['nodes']),module_nodes=len(rows),stages=len(rules),rule_version=config['version'],
                        calls=[{k:r.get(k) for k in ('method','path','status','duration_ms')} for r in trace],
                        model_calls=0, business_writes=0)
        except (ValueError,BusinessHttpError) as exc:
            raise HTTPException(409, '本地事件或规则校验未通过') from exc
        finally:
            http_trace.reset(token)
