"""Authenticated loopback-only paid rehearsal. Reuse the existing Agno budget session."""
import asyncio
import json
from pathlib import Path
import secrets
from time import time
from uuid import UUID

from fastapi import HTTPException, Request

from demo.business_service.local_contract import local_rules
from demo.business_service.local_rehearsal import rehearse, schema_for
from pydantic import ValidationError
from demo.business_service.public_api import SCOPE
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.runtime.event_live import Ledger
from judgment_agent.runtime.flow_console import load
from judgment_agent.runtime.native_view import safe
from judgment_agent.tools.business_http import http_trace
from judgment_agent.workflows.event_contract import deliveries


def offer():
    config = local_rules()
    opts = config['rehearsal']
    stages = {name:{k:stage[k] for k in ('source','agent_ref','skills','required_tools','operation','fields','path','positive_route','review_route','required','route','field','schema','queries','output_schema','empty_when_unavailable') if k in stage}
              for name,stage in config['stages'].items()}
    for name,stage in stages.items():
        if stage.get('agent_ref'):
            stage['policy'] = {**config['execution_policy'], **config['stages'][name].get('execution_policy',{})}
    return dict(on_model_exhausted=opts.get('on_model_exhausted'),module=config['module'],stages=stages,rule_version=config['version'],model_limit=opts['model_limit'],
                tenant_id=SCOPE[0],flow_code=config['flow_code'],version=opts['flow_version'],event_id=SCOPE[1],
                business_version=SCOPE[2],model=opts['model']['model_id'],rule_digest=snapshot_digest(config))


def debug_tree(rows, module):
    from demo.business_service.local_contract import module_nodes
    return dict(tree=rows, scope_codes=[n['node_code'] for n in module_nodes(rows, module)])


def explain_step(row, node, tree, steps, rule):
    """Only compare recorded evidence. Never add synthetic receipts or accepted output."""
    actions = row.get('动作', [])
    def parsed(text):
        try:
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else {}
        except (ValueError, TypeError):
            return {}
    if row.get('status') != 'failed':
        return
    if 'input' not in row:
        data = next((parsed(m.get('content')) for a in actions if a.get('kind')=='model'
                     for m in a.get('输入',[]) if m.get('role')=='user'), {})
        row['输入比对'] = []
        if data:
            row['请求输入'] = data
            for field in node.get('contract',{}).get('inputs',[]):
                name = field.removesuffix('?')
                if name not in data:
                    continue
                matches = [n['node_code'] for n in tree if n.get('contract',{}).get('output')==name
                           and 'output' in steps.get(n['node_code'],{})
                           and snapshot_digest(steps[n['node_code']]['output'])==snapshot_digest(data[name])]
                if len(matches)==1:
                    row['输入比对'].append(dict(来源节点=matches[0],结果名=name,内容=data[name]))
    if any(a.get('类型')=='ValidationError' or a.get('动作')=='模型响应失败' for a in actions):
        raw = next((parsed(a['输出']) for a in reversed(actions) if a.get('kind')=='model' and a.get('输出')), {})
        if raw:
            row['未通过输出'] = raw
            row['异常字段'] = [key for key,kind in rule.get('fields',{}).items()
                             if kind=='text' and not (isinstance(raw.get(key),str) and raw[key].strip())]


def field_review(row, rule, stages):
    """Replay structure only on the recorded value. No new execution receipts."""
    ref = rule.get('schema') if rule.get('operation') == 'validate' else None
    origin = stages.get(ref, {}) if ref else rule
    fields = origin.get('fields')
    value = (row.get('input', {}).get(rule.get('field')) if ref
             else row.get('未通过输出', row.get('output')))
    if origin.get('output_schema') and isinstance(value,dict):
        return dict(schema=ref,field=rule.get('field'),errors=schema_for(origin).errors(value))
    if not isinstance(fields, dict) or not isinstance(value, dict):
        return None
    errors = {}
    try:
        schema_for(dict(fields=fields)).model_validate(value, strict=True)
    except ValidationError as exc:
        for issue in exc.errors(include_input=False):
            errors[str(issue['loc'][0])] = issue['type']
    return dict(schema=ref, field=rule.get('field'), errors=errors)


def detail(ledger):
    state = ledger.get()
    snap = state['snapshot']
    if snap.get('mode')!='local-debug' or snap.get('tenant_id')!=SCOPE[0]:
        raise HTTPException(404)
    steps = state['steps']
    deliveries(steps)
    scope = dict(snap['offer'])
    for path in Path(__file__).with_name('rule_history').glob('*.json'):
        archived = json.loads(path.read_bytes())
        if snapshot_digest(archived)==scope.get('rule_digest'):
            scope['stages'] = {key:{**scope.get('stages',{}).get(key,{}),
                **{k:v for k,v in stage.items() if k in
                   ('operation','fields','path','positive_route','review_route','required','route','source','field','schema','queries')}}
                for key,stage in archived['stages'].items()}
            break
    for node in snap['tree']:
        code = node['node_code']
        if code in steps:
            stage = node.get('config',{}).get('binding',{}).get('stage')
            stages = scope.get('stages', {})
            rule = stages.get(stage, {})
            explain_step(steps[code],node,snap['tree'],steps,rule)
            review = field_review(steps[code],rule,stages)
            if review:
                steps[code]['结构复核'] = review
    for row in steps.values():
        row['检查'] = [a for a in row.get('动作',[]) if a.get('kind') in ('validation','failure')]
    return safe(dict(id=ledger.rid,local_debug=True,created_at=snap['created_at'],completed_at=state.get('ended'),
        status=state.get('status','running'),业务状态=state.get('message','真实模型调试中 · 不写业务结果'),
        编排=snap['tree'],scope_codes=snap.get('scope_codes'),步骤=list(steps.values()),调用=dict(模型=state['calls'],工具=state['tools']),
        HTTP=state['http'],结果=state.get('result'),配置=scope))


def record_failure(state, failure):
    for row in state['steps'].values():
        if row['status']=='running':
            row['status']='failed'
    actions = [a for row in state['steps'].values() for a in row.get('动作',[])]
    exhausted = any(a.get('重试耗尽') for a in actions)
    route = state['snapshot']['offer'].get('on_model_exhausted')
    state.update(status='failed',message='本机调试中断 · '+failure)
    if exhausted and route:
        state.update(result=dict(**route,action='review_required'),
                     message='模型重试耗尽 · 待确认 · '+route['reason']+' · 仅调试记录，未创建审核工单')
    elif any(a.get('预算拒绝') for a in actions):
        state['message']='预算或请求状态限制，已停止发送 · 已保留成功记录'


def install_console(app, connect, key):
    lock = asyncio.Lock()
    if hasattr(app.state,'business_client'):
        app.state.business_client.debug_offer = offer

    @app.get('/api/local-debug/runs')
    def recent():
        with connect() as conn:
            rows = conn.execute('''SELECT workflow_id AS id, created_at,
                coalesce(session_data#>>'{event_budget,status}','running') AS status
                FROM public.agno_sessions WHERE user_id='ops' AND session_type='workflow'
                AND session_id='budget-'||workflow_id AND workflow_id LIKE 'debug-%%'
                AND session_data#>>'{event_budget,snapshot,mode}'='local-debug'
                AND session_data#>>'{event_budget,snapshot,tenant_id}'=%s ORDER BY created_at DESC LIMIT 30''',
                (SCOPE[0],)).fetchall()
        return [dict(row,local_debug=True,来源='本机真实模型调试') for row in rows]

    @app.get('/api/local-debug/runs/debug-{request_id}')
    def read(request_id:UUID):
        try:
            return detail(Ledger(connect,'debug-'+request_id.hex))
        except ValueError as exc:
            raise HTTPException(404,'无可核验的运行记录') from exc

    @app.post('/api/local-debug/runs')
    async def run(request:Request,body:dict):
        if (request.headers.get('origin')!='http://'+request.headers['host'] or
                not secrets.compare_digest(request.headers.get('x-editor',''),key)):
            raise HTTPException(403)
        if body.pop('confirmed',None) is not True:
            raise HTTPException(422,'必须确认收费')
        try:
            uid = UUID(str(body.pop('request_id',None)))
        except ValueError as exc:
            raise HTTPException(422,'请求编号无效') from exc
        digest = body.pop('digest',None)
        if body!=offer() or type(body.get('version')) is not int:
            raise HTTPException(409,'调试授权范围或配置变化，请刷新')
        if lock.locked():
            raise HTTPException(409,'已有真实调试在运行，请查看执行历史')
        async with lock:
            with connect() as conn:
                flow = load(conn,body['flow_code'],body['version'])
            if flow['status']!='DRAFT' or flow['latest']!=body['version'] or digest!=flow['digest']:
                raise HTTPException(409,'流程版本变化，请刷新')
            ledger = Ledger(connect,'debug-'+uid.hex)
            snap = dict(mode='local-debug',tenant_id=SCOPE[0],offer=body,**debug_tree(flow['nodes'], body['module']),
                        created_at=time(),digest=digest)
            if not ledger.create(snap):
                old = ledger.get()['snapshot']
                if old.get('offer')!=body or old.get('digest')!=digest:
                    raise HTTPException(409,'请求号已被其他参数使用')
                return detail(ledger)
            trace = []
            token = http_trace.set(trace)
            result = None
            try:
                result = await rehearse(connect,app.state.business_client,ledger,expected=(digest,body['rule_digest']))
            except Exception as exc:
                failure = type(exc).__name__
            finally:
                http_trace.reset(token)
                with ledger.edit() as state:
                    state['http'] = safe(trace)+state['http']
                    state['ended'] = time()
                    if result is None:
                        record_failure(state,locals().get('failure','取消'))
                    else:
                        state.update(status='completed',result=safe(result),message='本机真实模型调试完成 · '+
                            str(result.get('route',''))+' · 未写业务结果')
            return detail(ledger)
