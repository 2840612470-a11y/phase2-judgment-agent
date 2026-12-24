"""Local demo only. Immutable revisions, no publish or arbitrary executable bindings."""
import re
import secrets
from uuid import uuid4
import asyncio
from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.native_view import safe
from judgment_agent.runtime.event_live import checked_contracts
from fastapi.responses import StreamingResponse
import json
from judgment_agent.runtime.event_trials import EventRequest, freeze_parallel
from judgment_agent.workflows.event_parallel import run_preview

FLOWS = ['corn-judgment','event-library']
SLOTS = {'Step':(), 'Condition':('steps','else_steps'), 'Router':('choices',),
         'Steps':('steps',), 'Loop':('steps',), 'Parallel':('steps',)}
FIELDS = 'node_code node_name node_type parent_code slot position config contract remark'.split()


def check_base(base, body):
    if any(base[k] != body.get(k) for k in ('digest','latest')):
        raise HTTPException(409,'版本已变化，请保留修改并重新加载比较')


def validate(nodes, original):
    def fail(reason):
        raise HTTPException(422, reason)
    if not isinstance(nodes,list) or not 1 <= len(nodes) <= 150:
        fail('节点数量须为 1–150')
    ids, positions, ordered = {}, set(), []
    for n in nodes:
        if not isinstance(n,dict) or set(n)!=set(FIELDS):
            fail('节点字段不完整')
        k=n['node_code']
        if not isinstance(k,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,64}',k) or k in ids:
            fail('节点编码重复或非法：'+str(k)[:64])
        ids[k]=n
        if not isinstance(n['node_name'],str) or not 1<=len(n['node_name'].strip())<=100 or (n['remark'] is not None and (not isinstance(n['remark'],str) or len(n['remark'])>1000)):
            fail(k+'：名称或说明无效')
        if not isinstance(n['node_type'],str) or n['node_type'] not in SLOTS or not any(o['node_type']==n['node_type'] and o['config']==n['config'] for o in original):
            fail(k+'：只能使用此版本已注册的同类型绑定')
        if n['node_type']=='Loop' and not 1<=n['config'].get('max_iterations',0)<=100:
            fail(k+'：循环必须有上限')
        if not isinstance(n['contract'],dict) or not isinstance(n['slot'],str) or not isinstance(n['parent_code'],(str,type(None))):
            fail(k+'：契约或槽位非法')
        pos=n['parent_code'],n['slot'],n['position']
        if type(pos[2]) is not int or not 1<=pos[2]<=10000 or pos in positions:
            fail(k+'：同一分支序号重复或非法')
        positions.add(pos)
    for k,n in ids.items():
        parent=n['parent_code']
        if parent is not None and parent not in ids:
            fail(k+'：找不到父节点')
        if n['slot'] not in (SLOTS[ids[parent]['node_type']] if parent else ('steps',)):
            fail(k+'：父节点不支持该槽位')
        if n['node_type']!='Step' and not any(x['parent_code']==k for x in nodes):
            fail(k+'：容器缺少子节点')
    def walk(parent,available):
        for n in sorted((x for x in nodes if x['parent_code']==parent),key=lambda x:(x['slot'],x['position'])):
            k=n['node_code']; ordered.append(n)
            c=n['contract'];old=next((x['contract'] for x in original if x['node_code']==k),{})
            if c!=old:
                if set(c)-{'inputs','output','sources'} or any(not isinstance(c.get(key,[]),list) for key in ('inputs','sources')):
                    fail(k+'：不支持该契约')
                for key in ('inputs','sources'):
                    if any(not isinstance(x,str) or x not in available for x in c.get(key,[])):
                        fail(k+'：引用了不可达的上游字段')
                if 'output' in c and (not isinstance(c['output'],str) or not re.fullmatch('[a-zA-Z_][a-zA-Z_0-9]{0,63}',c['output'])):
                    fail(k+'：输出字段非法')
            child=walk(k,available.copy())
            if not parent or ids[parent]['node_type'] in ('Steps','Loop'):
                available.add(k)
                if isinstance(c.get('output'),str):available.add(c['output'])
                if n['node_type'] in ('Steps','Parallel'):available.update(child)
        if parent and ids[parent]['node_type']=='Parallel':
            for x in nodes:
                if x['parent_code']==parent:
                    available.add(x['node_code'])
                    if isinstance(x['contract'].get('output'),str):available.add(x['contract']['output'])
        return available
    walk(None,{'event'})
    if len(ordered)!=len(nodes):fail('存在循环父子引用')
    for o in original:
        for field in ('sources','inputs'):
            for ref in o['contract'].get(field,[]):
                if o['node_code'] in ids and ref in ids[o['node_code']]['contract'].get(field,[]) and any(ref in (x['node_code'],x['contract'].get('output')) for x in original) and not any(ref in (x['node_code'],x['contract'].get('output')) for x in nodes):
                    fail(o['node_code']+'：仍引用已移除的上游 '+ref)
    return ordered


def load(c,code,version):
    if code not in FLOWS: raise HTTPException(404)
    row=c.execute("""SELECT flow_name,status,(SELECT max(version) FROM public.orchestration WHERE tenant_id='demo' AND flow_code=%s) latest
        FROM public.orchestration WHERE tenant_id='demo' AND flow_code=%s AND version=%s""",(code,code,version)).fetchone()
    if not row:raise HTTPException(404)
    nodes=c.execute("""SELECT node_code,node_name,node_type,parent_code,slot,position,config,contract,remark FROM public.orchestration_node
        WHERE tenant_id='demo' AND flow_code=%s AND version=%s ORDER BY parent_code NULLS FIRST,slot,position""",(code,version)).fetchall()
    if safe(nodes)!=nodes:raise HTTPException(409,'含不可公开字段，禁止编辑')
    return dict(**row,nodes=nodes,digest=snapshot_digest({'nodes':nodes,'name':row['flow_name']}))


def save(c,code,version,body,write):
    if write:c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',('demo:flow:'+code,))
    base=load(c,code,version);check_base(base,body)
    nodes=validate(body.get('nodes'),base['nodes'])
    if not write:return {'count':len(nodes)}
    new=base['latest']+1
    c.execute("""INSERT INTO public.orchestration(tenant_id,flow_code,version,flow_name,options,remark)
        SELECT tenant_id,flow_code,%s,flow_name,options,remark FROM public.orchestration WHERE tenant_id='demo' AND flow_code=%s AND version=%s""",(new,code,version))
    for n in nodes:
        c.execute("""INSERT INTO public.orchestration_node(tenant_id,flow_code,version,node_code,node_name,node_type,parent_code,slot,position,config,contract,remark)
            VALUES ('demo',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(code,new,*(Jsonb(n[k]) if k in ('config','contract') else n[k] for k in FIELDS)))
    return {'version':new}


def live_blockers(flow, services):
    blockers = []
    if flow['version'] != flow['latest']:
        blockers.append('非当前最新版本')
    if flow['status'] != 'PUBLISHED':
        blockers.append('编排未发布')
    if services is None:
        blockers.append('未接入正式业务服务')
    elif not blockers:
        ready = getattr(services, 'ready', None)
        if not callable(ready) or ready(flow) is not True:
            blockers.append('部署或资源尚未通过就绪检查')
    return blockers


def flow_routes(connect, client, edit_key, *, services=None):
    router=APIRouter(prefix='/api/flows')
    @router.get('')
    def listing(latest_only:bool=False):
        distinct = 'DISTINCT ON (flow_code)' if latest_only else ''
        with connect() as c:
            return c.execute(f"""SELECT {distinct} flow_code,flow_name,version,status,created_at
                FROM public.orchestration WHERE tenant_id='demo' AND flow_code=ANY(%s)
                ORDER BY flow_code,version DESC""",(FLOWS,)).fetchall()
    @router.get('/functions')
    def functions():
        from judgment_agent.workflows.native_rules import REFS
        return {'native_refs':{k:sorted(v) for k,v in REFS.items() if k in ('executor_ref','selector','evaluator','end_condition')}}
    @router.get('/{code}/{version}')
    def detail(code:str,version:int):
        with connect() as c:base = load(c,code,version)
        base.update(flow_code=code, version=version)
        base['live_blockers'] = live_blockers(base, services)
        base['live_ready'] = not base['live_blockers']
        offer = getattr(client,'debug_offer',None)
        if callable(offer) and version==base['latest'] and base['status']=='DRAFT':
            scope = offer()
            if (scope['flow_code'],scope['version'])==(code,version):
                base['local_debug'] = scope
        base['executable'] = False
        if code=='event-library' and version==base['latest'] and base['status']=='DRAFT':
            try:
                checked_contracts(base['nodes'], version)
                base['executable'] = True
            except ValueError:
                pass
        return base
    @router.post('/{code}/{version}/{action}')
    async def change(code:str,version:int,action:str,body:dict,request:Request):
        if request.headers.get('origin')!='http://'+request.headers['host'] or not secrets.compare_digest(request.headers.get('x-editor',''),edit_key):raise HTTPException(403)
        if action in ('drafts','validate'):raise HTTPException(403,'流程编排目前只读')
        if action not in ('preview','stream'):raise HTTPException(404)
        base=detail(code,version);check_base(base,body)
        if version!=base['latest']:raise HTTPException(409,'仅允许预演最新版本，请刷新')
        if code!='event-library':raise HTTPException(409,'此流程尚未接入预演')
        try:
            contracts = checked_contracts(base['nodes'], version)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        req=EventRequest(request_id=uuid4(),event_id='SAMPLE-CORN',business_version='v1',flow_code=code)
        refs=[n['config']['binding'] for n in base['nodes'] if 'binding' in n['config']]
        rules=await asyncio.to_thread(freeze_parallel,req,client,bindings=[(b['module'],b['stage']) for b in refs])
        async def execute(notify=None):
            result=await run_preview(rules,client,contracts=contracts,notify=notify)
            return safe(dict(**result,version=version,编排=base['nodes']))
        if action=='preview':return await execute()

        async def stream():
            updates = asyncio.Queue()
            def emit(data):
                updates.put_nowait(json.dumps(safe(data), ensure_ascii=False)+'\n')
            def notify(key, row):
                emit({'step':dict(row, 编号=key)})
            async def produce():
                try:
                    emit({'result':await execute(notify)})
                except Exception:
                    emit({'error':'预演中断，未写入正式结果'})
                finally:
                    updates.put_nowait(None)
            task = asyncio.create_task(produce())
            try:
                while (packet := await updates.get()) is not None:
                    yield packet
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        return StreamingResponse(stream(), media_type='application/x-ndjson')
    return router
