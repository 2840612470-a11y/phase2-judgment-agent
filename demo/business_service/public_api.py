"""Loopback Demo enterprise boundary. No DDL, no access to historical forms."""
import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from psycopg.types.json import Jsonb

SCOPE = ('demo', 'EVT-CORN-001', 'v1')
WHERE = ' WHERE tenant_id=%s AND event_id=%s AND business_version=%s'
GROUPS = ('event', 'snapshot', 'task', 'topics', 'analyst_plan', 'analyst_results', 'dispatch_log', 'evaluation')


def merge_unit(row, receipt):
    key, unit = receipt['receipt_id'], receipt['unit_key']
    results, receipts = row['analyst_results'], row['receipts']
    if key in receipts or unit in results:
        if receipts.get(key) != receipt or results.get(unit) != receipt['fields']:
            raise HTTPException(409, '回执或结果冲突')
        return
    results[unit] = receipt['fields']
    receipts[key] = receipt


def routes(connect, token):
    def auth(authorization: str = Header(default='')):
        if not secrets.compare_digest(authorization, 'Bearer ' + token):
            raise HTTPException(403)

    router = APIRouter(prefix='/demo', dependencies=[Depends(auth)])

    def read(c, lock=False):
        row = c.execute('SELECT task_id,event,snapshot,task,topics,analyst_plan,analyst_results,'
                        'dispatch_log,evaluation,receipts FROM public.judgment_wide' + WHERE
                        + (' FOR UPDATE' if lock else ''), SCOPE).fetchone()
        if not row:
            raise HTTPException(404)
        return row

    def identity(row, body):
        if not row['task_id'] or body.get('task_id') != row['task_id'] or body.get('business_version') != SCOPE[2]:
            raise HTTPException(409, '任务版本不匹配')

    @router.get('/event-library/rules')
    def event_rules():
        return {'tenant_id': SCOPE[0], 'module': 'event_library', 'version': 'demo-1',
                'model_ref': 'qwen3.6-plus', 'retries': 2, 'redline': None, 'source': '模拟业务服务',
                'matrix': {'高风险': ['进研判并出快评', '进研判'], '中风险': ['进研判', '不研判'],
                           '低风险': ['不研判', '不研判']}}

    @router.post('/internal/module-rules/batch-resolve')
    def batch_rules(body: dict):
        from demo.business_service.preview_scope import STAGES, FUNCTIONS, SINGLE
        from uuid import UUID
        try:
            UUID(str(body.get('request_id')))
        except ValueError as exc:
            raise HTTPException(422) from exc
        eid = body.get('event_id')
        if eid not in (SCOPE[1], 'SAMPLE-CORN') or body.get('business_version') != 'v1':
            raise HTTPException(404)
        allowed = {'event-library': {'event_library'}, 'corn-judgment': set(STAGES)}
        flow, scopes = body.get('flow_code'), body.get('scopes')
        if not isinstance(flow, str) or not isinstance(scopes, list) or not scopes:
            raise HTTPException(422)
        if eid == SCOPE[1]:
            from demo.business_service.local_contract import local_rules, batch
            config = local_rules()
            if flow != config['flow_code']:
                raise HTTPException(409, '未配置该流程的建档事件规则，禁止使用预演规则')
            return batch(config, body, SCOPE)
        rules, modules, seen = event_rules(), [], set()
        for scope in scopes:
            if not isinstance(scope, dict):
                raise HTTPException(422)
            module, names = scope.get('module'), scope.get('stages')
            if (not isinstance(module, str) or module not in allowed.get(flow, set()) or module in seen
                    or not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names)
                    or len(set(names)) != len(names) or not set(names) <= STAGES[module]):
                raise HTTPException(422)
            seen.add(module)
            rows = []
            for name in names:
                row = {'stage': name}
                if name in SINGLE:
                    row['execution_policy'] = {'max_model_calls': 1, 'max_tool_calls': 0}
                elif name == 'baseline':
                    row['execution_policy'] = {'max_retries': 0}
                if name == 'release':
                    row.update(matrix=rules['matrix'], redline=80 if eid == 'SAMPLE-CORN' else None)
                elif name not in FUNCTIONS | {'report', 'analysis'}:
                    row['model_ref'] = rules['model_ref']
                rows.append(row)
            modules.append(dict(module=module, version='demo-2', stages=rows,
                                execution_policy={'max_retries': rules['retries'], 'max_model_calls': 5}))
        return dict(tenant_id='demo', category_id='corn', event_id=eid, business_version='v1',
                    snapshot_id='demo-2:' + eid, modules=modules)

    @router.post('/event-library/query/{kind}')
    def query_evidence(kind: str, body: dict):
        if body.get('event_id') == SCOPE[1] and connect is not None:
            from demo.business_service.local_contract import evidence_status
            return evidence_status(connect, SCOPE, kind, body)
        if body.get('event_id') != 'SAMPLE-CORN' or body.get('version') != 'v1':
            raise HTTPException(404)
        sample = event_detail('SAMPLE-CORN', 'v1')
        sample['candidates'] = [dict(id='H-CORN-01', category='供给', variety='玉米', date='2026-10-01',
            title='模拟港口暂停玉米卸货', analysis='短期采购受阻', impact='模拟局部供应收紧',
            content_type='突发事件型', topic='玉米卸货暂停')]
        sample['trend_history'] = sample['candidates']
        prices = {'H-CORN-01': 1.8}
        if kind == 'history' and body.get('category') in ('供给','需求','库存','成本利润','价差结构','成交指标','上下游关系','事件驱动'):
            rows = [x for x in sample['candidates'] if x['category'] == body['category']]
        elif kind == 'graph':
            rows = sample['graph_paths']
        elif kind == 'market' and isinstance(body.get('ids'), list):
            rows = [{'id': x['id'], 'price_chg_7d_aft': prices.get(x['id'])}
                    for x in sample['candidates'] if x['id'] in body['ids']]
        elif kind == 'trend' and body.get('topic') and body.get('category'):
            rows = [x for x in sample['trend_history'] if x['topic'] == body['topic'] and x['category'] == body['category']][:3]
        else:
            raise HTTPException(422)
        return dict(tenant_id='demo', event_id='SAMPLE-CORN', version='v1', kind=kind, rows=rows,
                    source='合成业务样例')

    @router.get('/events/{event_id}/versions/{version}')
    def event_detail(event_id: str, version: str):
        if version != SCOPE[2] or event_id not in (SCOPE[1], 'SAMPLE-CORN'):
            raise HTTPException(404)
        if event_id == 'SAMPLE-CORN':
            return {'tenant_id': 'demo', 'event_id': event_id, 'version': version, 'variety': '玉米',
                    'variety_code': 'C', 'source': '合成联调样例，非真实资讯', 'candidates': [],
                    'original': '模拟港口暂停玉米卸货，短期采购受阻。',
                    'graph_paths': [['港口卸货', '玉米到港供应', '采购可得性']], 'trend_history': [],
                    'extraction': {'来源': 'SAMPLE-NEWS', '报告名称': '模拟港口作业通知',
                                   '事件类型': '突发事件型', '时间': '2026-12-01',
                                   '事件本身': '模拟港口暂停玉米卸货', '事件分析': '短期采购受阻',
                                   '事件对行情的影响': '模拟局部供应收紧'}}
        with connect() as c:
            row = c.execute('SELECT event FROM public.judgment_wide' + WHERE, SCOPE).fetchone()
        if not row:
            raise HTTPException(404)
        return row['event']

    @router.post('/tasks')
    def task(body: dict):
        if body != {'event_id': SCOPE[1], 'business_version': SCOPE[2]}:
            raise HTTPException(403)
        with connect(write=True) as c:
            row = read(c, True)
            if row['task_id']:
                identity(row, row['task'])
                return row['task']
            if any(row[k] for k in (*GROUPS[2:], 'receipts')):
                raise HTTPException(409, '已有孤立业务数据')
            result = {**body, 'task_id': 'task-' + uuid4().hex}
            c.execute('UPDATE public.judgment_wide SET task_id=%s,task=%s' + WHERE,
                      (result['task_id'], Jsonb(result), *SCOPE))
            return result

    @router.get('/tasks/{tid}/form')
    def form(tid: str):
        with connect() as c:
            row = read(c)
            identity(row, {'task_id': tid, 'business_version': 'v1'})
            return {**row['task'], 'groups': {k: row[k] for k in GROUPS}}

    @router.get('/tasks/{tid}/inputs')
    def inputs(tid: str):
        return form(tid)['groups']['snapshot']

    @router.get('/receipts/{key}')
    def receipt(key: str):
        with connect() as c:
            records = read(c)['receipts']
            return {'status': 'committed', 'receipt': records[key]} if key in records else {'status': 'absent'}

    @router.post('/stages/{stage}')
    def save(stage: str, body: dict):
        with connect(write=True) as c:
            row = read(c, True)
            identity(row, body)
            data = body.get('value')
            if stage == 'assignment' and isinstance(data, dict) and set(data) == {'topics', 'analyst_plan', 'dispatch_log'}:
                if not data['analyst_plan'].get('units') or not data['topics']:
                    raise HTTPException(422)
                if any(row[k] for k in data):
                    if any(row[k] != data[k] for k in data):
                        raise HTTPException(409, '计划已冻结')
                else:
                    c.execute('UPDATE public.judgment_wide SET topics=%s,analyst_plan=%s,dispatch_log=%s' + WHERE,
                              (Jsonb(data['topics']), Jsonb(data['analyst_plan']), Jsonb(data['dispatch_log']), *SCOPE))
            elif stage == 'handoff' and isinstance(data, dict) and data.get('published') is False:
                if not row['analyst_results'] or data.get('handoff_status') != 'READY_FOR_REPORT':
                    raise HTTPException(422)
                if row['evaluation'] and row['evaluation'] != [data]:
                    raise HTTPException(409)
                c.execute('UPDATE public.judgment_wide SET evaluation=%s' + WHERE, (Jsonb([data]), *SCOPE))
            else:
                raise HTTPException(422)
            return {'stage': stage}

    @router.post('/field-updates')
    def update(body: dict):
        from judgment_agent.validators.mapping import FieldError, check_write_fields
        with connect(write=True) as c:
            row = read(c, True)
            identity(row, body)
            fields, unit = body.get('fields'), body.get('unit_key')
            try:
                check_write_fields(fields)
            except FieldError as exc:
                raise HTTPException(422) from exc
            planned = {u['unit_key']: u for u in row['analyst_plan'].get('units', [])}
            if unit not in planned or unit != f"{fields.get('analyst_id')}:Q{fields.get('topic_no')}":
                raise HTTPException(403)
            key = f"demo-{SCOPE[1]}-v1-r1-{unit.replace(':', '-')}-analysis"
            if body.get('idempotency_key') != key:
                raise HTTPException(409)
            if (set(fields) != {'status', 'references', 'summary', 'analyst_id', 'topic_no'}
                    or fields['status'] not in ('已输出', '无贡献') or not fields['summary'].strip()
                    or not set(fields['references']) <= {'event', 'snapshot', *planned[unit]['data']}
                    or (fields['status'] == '已输出' and not fields['references'])):
                raise HTTPException(422)
            record = {**row['task'], 'receipt_id': key, 'unit_key': unit, 'fields': fields}
            merge_unit(row, record)
            c.execute('UPDATE public.judgment_wide SET analyst_results=%s,receipts=%s' + WHERE,
                      (Jsonb(row['analyst_results']), Jsonb(row['receipts']), *SCOPE))
            return record

    return router
