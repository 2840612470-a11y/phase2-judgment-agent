"""Loopback business method catalog. Never accept URLs or executable expressions."""
import inspect
import json
from fastapi import APIRouter, HTTPException, Request
from judgment_agent.tools.business_http import BusinessHttpClient, BusinessHttpError, http_trace
from judgment_agent.runtime.native_view import safe

LABELS = dict(create_task='创建任务', write_analysis='写入分析', save_stage='保存阶段',
              read_form='读取任务表单', read_baseline='查询底数', read_event='旧版事件查询',
              read_baseline_preview='预览底数', submit_verified='提交与核验', verify_write='核验写入',
              lookup_receipt='幂等回执', preview_update='预览更新', http_get='底层查询封装')


def catalog():
    methods = []
    for name, fn in inspect.getmembers(BusinessHttpClient, inspect.isfunction):
        if name.startswith('_') or name == 'close':
            continue
        spec = getattr(fn, 'debug_read', None)
        methods.append(dict(name=name, label=spec[0] if spec else LABELS.get(name, '未授权方法'),
            signature=str(inspect.signature(fn)), example=spec[1] if spec else None, enabled=bool(spec)))
    return sorted(methods, key=lambda m: not m['enabled'])


def dispatch(client, name, args):
    entry = next((m for m in catalog() if m['name'] == name and m['enabled']), None)
    if not entry or not isinstance(args, dict) or len(json.dumps(args)) > 4096:
        raise ValueError('不允许调试该方法或参数过长')
    example = entry['example']
    if set(args) != set(example) or any(type(v) is not type(example[k]) for k, v in args.items()):
        raise ValueError('请求参数不符合示例结构')
    if any(args[k] != example[k] for k in ('event_id', 'version') if k in args):
        raise ValueError('仅限指定合成事件和版本')
    if 'request' in args and args['request'].get('event_id') != 'SAMPLE-CORN':
        raise ValueError('仅限合成事件')
    trace = []
    token = http_trace.set(trace)
    try:
        result = getattr(client, name)(**args)
        return safe(dict(name=name, status=trace[-1]['status'], calls=trace, result=result))
    finally:
        http_trace.reset(token)


def console_routes(client):
    router = APIRouter(prefix='/api/business')
    router.add_api_route('/methods', catalog, methods=['GET'])

    @router.post('/methods/{name}')
    def execute(name: str, args: dict, request: Request):
        if request.headers.get('origin') != 'http://' + request.headers['host']:
            raise HTTPException(403)
        try:
            return dispatch(client, name, args)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, '方法未开放或参数不合规') from exc
        except BusinessHttpError as exc:
            raise HTTPException(502, '模拟业务接口未返回有效数据') from exc
    return router
