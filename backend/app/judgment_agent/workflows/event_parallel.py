"""原生事件库并行预演。只接合成事件，不启动队列或写入业务数据。"""
import asyncio
import math
from datetime import date
from time import monotonic

from agno.workflow import Condition, Parallel, Router, Step, StepOutput, Workflow

from judgment_agent.core.execution_policy import ExecutionPolicy
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.workflows.event_contract import action, deliveries, resolve as resolve_ports, verify


def preview_contracts():
    import json
    from pathlib import Path
    return json.loads((Path(__file__).resolve().parents[4] / 'demo' / 'preview_contracts.json').read_text(encoding='utf8'))


def resolve(contracts, code, values):
    # Only the legacy synthetic preview addresses inputs by producer rather than port.
    available = dict(values)
    if 'event_judge' in available:
        available['classify'] = available.pop('event_judge')
    _, links = resolve_ports(contracts, code, available)
    return {('event_judge' if x['来源节点'] == 'classify' else x['来源节点']): x['内容']
            for x in links if x['已接收']}, links
from judgment_agent.workflows.event_library import (
    CATEGORIES, Understanding, destination, matches, validate_analysis, validate_source,
)


async def sample_reply(code, data):
    """合成回包，不作为客户数据或模型证据。"""
    await asyncio.sleep(0)
    if code == 'judge':
        src = data['事件']
        return {'事件理解': {'来源': src['来源'], '报告名称': src['报告名称'], '内容类型': src['事件类型'],
            '相关性结论': '相关', '置信度': 92, '相关维度': ['获取难度'], '相关性理由': '卸货暂停影响到港采购',
            '涉及主体': ['港口'], '话题': '玉米卸货暂停', '读数': ''},
            '分类': '供给', '方向': 'BULL', '方向依据': '短期可采购供应收紧'}
    if code == 'match':
        return [[data['id'], item['id'], 90, 90, 90, 90] for item in data['候选']]
    if code == 'risk':
        high = (data['均值绝对值'] or 0) >= 3
        return {'风险等级': '高风险' if high else '中风险', '依据': '历史波动达到高风险线' if high else '局部物流中断'}
    if code == 'graph':
        paths = data['候选路径'][:1]
        return {'图谱位置': [p[0] for p in paths], '影响路径': paths, '传导分析': '卸货暂停可能推迟入库，尚缺分流信息'}
    if code == 'trend':
        return {'走向': '无法判断', '把握': '低', '最可能结果': '', '依据': ['持续时间未知', '缺少可用库存'],
                '关注信号': ['恢复时间', '替代运力', '可用库存']}
    raise ValueError('未注册的预演环节')


class PreviewBudget:
    """每个预演分支独占，计数只适用于单次无副作用预演。"""
    def __init__(self, rule, record, invoke):
        self.policy = ExecutionPolicy.model_validate(rule['policy'])
        self.record = record
        self.invoke = invoke
        self.usage = record['预算'] = {'限额': rule['policy'], '来源': rule['origins'], '正常请求': 0,
                                      '重试': 0, '工具': 0, '模型实发': 0, '模拟调用': []}

    def tool(self):
        if self.usage['工具'] >= self.policy.max_tool_calls:
            raise ValueError('工具预算耗尽')
        self.usage['工具'] += 1

    async def call(self, code, data, validate):
        if self.usage['正常请求'] >= self.policy.max_model_calls:
            raise ValueError('正常模型请求预算耗尽')
        self.usage['正常请求'] += 1
        for attempt in range(self.policy.max_retries + 1):
            self.usage['重试'] += int(attempt > 0)
            entry = {'环节': code, '重试序号': attempt, '校验': '失败'}
            self.usage['模拟调用'].append(entry)
            try:
                action(self.record, '模拟模型请求' if not attempt else '模拟重试', 环节=code, 入参=data, 次数=attempt+1)
                raw = await asyncio.wait_for(self.invoke(code, data), self.policy.step_timeout_seconds)
                result = validate(raw)
                action(self.record, '模拟返回校验通过', 环节=code, 返回=raw)
            except (ValueError, TypeError, KeyError, TimeoutError) as exc:
                action(self.record, '模拟调用或校验失败', 环节=code, 原因=str(exc)[:100] if type(exc) is ValueError else type(exc).__name__)
                if attempt == self.policy.max_retries:
                    raise ValueError(f'{code} 返回或超时校验失败，已耗尽重试') from exc
            else:
                entry['校验'] = '通过'
                return result


def _classification(raw, src):
    u = Understanding.model_validate(raw['事件理解'])
    if (u.来源, u.报告名称, u.内容类型) != (src['来源'], src['报告名称'], src['事件类型']):
        raise ValueError('原事件与判别来源不一致')
    if (raw['分类'] not in CATEGORIES or raw['方向'] not in ('BULL', 'BEAR', 'NEUTRAL')
            or not isinstance(raw['方向依据'], str) or not raw['方向依据'].strip()):
        raise ValueError('分类或方向不合规')
    return u, raw['分类'], raw['方向'], raw['方向依据']


def _risk(raw, avg):
    level, reason = raw['风险等级'], raw['依据']
    if (level not in ('高风险', '中风险', '低风险') or not isinstance(reason, str) or not reason.strip()
            or avg is not None and (avg >= 3 and level != '高风险' or avg >= 1 and level == '低风险')):
        raise ValueError('风险与行情不符')
    return level, reason


async def judge(event, budget):
    src, eid = event['extraction'], event['event_id']
    u, category, direction, reason = await budget.call('judge', {'事件': src, '品种': event['variety']},
                                                        lambda raw: _classification(raw, src))
    if hasattr(budget, 'query'):
        candidates = await budget.query('history_candidates', category=category)
    else:
        budget.tool()
        candidates = event.get('candidates')
        action(budget.record, '从样例读取历史候选', 分类=category, 返回=candidates)
    if not isinstance(candidates, list):
        raise ValueError('缺少候选查询证据')
    history = {}
    for item in candidates:
        key = item['id']
        if (not isinstance(key, str) or not key or key == eid or key in history or item['category'] != category
                or item['variety'] != event['variety'] or date.fromisoformat(item['date']) >= date.fromisoformat(src['时间'])):
            raise ValueError('候选身份、分类或时点不符')
        history[key] = item
    action(budget.record, '核对候选身份、品种、分类与日期', 数量=len(history), 结果='通过' if history else '无候选，跳过匹配')
    rows = await budget.call('match', {'id': eid, '事件': src, '候选': candidates},
                             lambda raw: matches(eid, list(history), raw)) if candidates else []
    ids = [r['id'] for r in rows if r['等级'] == '高']
    if hasattr(budget, 'query') and ids:
        market = await budget.query('market_history', ids=ids)
        if len(market) != len(ids) or {m['id'] for m in market} != set(ids):
            raise ValueError('行情覆盖范围不一致')
        prices = [m.get('price_chg_7d_aft') for m in market]
    else:
        prices = [history[key].get('price_chg_7d_aft') for key in ids]
    prices = [p for p in prices if p is not None]
    if any(type(p) not in (int, float) or not math.isfinite(p) for p in prices):
        raise ValueError('历史行情非法')
    avg = abs(sum(prices) / len(prices)) if prices else None
    action(budget.record, '核对七日行情并计算均值绝对值', 高匹配事件=ids, 有效行情=prices, 结果=avg)
    level, basis = await budget.call('risk', {'事件': src, '分类': category, '方向': direction,
        '均值绝对值': avg, '匹配': rows}, lambda raw: _risk(raw, avg))
    return dict(event_id=eid, business_version=event['version'], content_type=u.内容类型,
                related=u.相关性结论 == '相关', confidence=u.置信度, relevance_dimensions=u.相关维度,
                reason=u.相关性理由, entities=u.涉及主体, topic=u.话题, reading=u.读数, category=category,
                direction=direction, direction_reason=reason, similar_events=rows, risk_level=level,
                risk_reason=basis, source=u.来源, report_name=u.报告名称)


def build_parallel(snap, client, trace, values, *, invoke, contracts=None, notify=None):
    configured = contracts is not None
    if not configured:
        contracts = preview_contracts()
    verify(contracts)
    from judgment_agent.runtime.event_trials import read_event
    if snapshot_digest({k: v for k, v in snap.items() if k != 'digest'}) != snap['digest']:
        raise ValueError('规则快照被修改')
    req, stages = snap['request'], snap['stages']
    if req['event_id'] != 'SAMPLE-CORN' or snap['tenant_id'] != 'demo':
        raise ValueError('仅允许合成事件')
    def make_budget(stage, record):
        return PreviewBudget(stages[stage], record, invoke)
    labels = LABELS

    def step(key, fn, name=None):
        async def run(step_input):
            started = monotonic()
            record = trace[key] = {'status': 'running', 'name': labels[key]}
            try:
                code = name or key
                record.update(节点=code, 取参依据='冻结契约' if configured else '旧版内置映射', 结果名=contracts[code]['output'])
                args, record['上游'] = resolve(contracts, code, {**values, 'request': req})
                action(record, '读取输入参数', 来源=record['上游'])
                if notify:
                    notify(key, record)
                value = await fn(record, args)
                record.update(status='completed', 校验='通过', output=value)
                action(record, '生成节点结果', 结果名=record['结果名'], 说明=record.get('说明'), 输出=value)
                if key in labels:
                    checks = {'read': [('事件身份', '合成事件及指定版本', req['event_id'])],
                              'graph_path': [('路径', '只能选授权候选，起点去重', value.get('图谱位置') if isinstance(value,dict) else None)],
                              'initial_judge': [('依据数量','2–5',len(value.get('依据',[])) if isinstance(value,dict) else None),('关注信号数量','3',len(value.get('关注信号',[])) if isinstance(value,dict) else None)],
                              'release': [('路由决策','红线、相关性与风险矩阵或待确认兜底',value)],
                              'route': [('实际分支','按放行结果选择',record.get('input'))]}
                    if key=='event_judge':
                        checks[key]=[('置信度','整数 0–100',value['confidence']),('分类','八类枚举',value['category']),('方向','BULL / BEAR / NEUTRAL',value['direction']),('风险','风险枚举与有效行情阈值',value['risk_level'])]
                    record['检查']=[dict(检查项=a,预期=b,实际=c,结果='通过') for a,b,c in checks[key]]
                values[key] = value
            except Exception as exc:
                record.update(status='failed', 校验=str(exc) if type(exc) is ValueError else '输入或调用不合规')
                action(record, '处理失败', 原因=record['校验'])
            finally:
                record['duration_ms'] = round((monotonic() - started) * 1000)
            if notify:
                notify(key, record)
            return StepOutput(content=record, stop=key == 'read' and key not in values,
                              success=key != 'read' or key in values)
        return Step(name=name or key, executor=run, max_retries=0)

    async def read(record, args):
        req = record['input'] = args['request']
        action(record, '请求建档事件 · 模拟业务接口', 事件=req['event_id'], 版本=req['business_version'])
        event = await asyncio.to_thread(read_event, client, req['event_id'], req['business_version'])
        validate_source(event)
        return event

    async def classify(record, values):
        event = values['read']
        record['input'] = {'事件': event['extraction'], '品种': event['variety']}
        record['说明'] = '08 理解、04 分类、05 方向 → 06 匹配（明确空候选跳过）→ 07 风险'
        return await judge(event, make_budget('event_judge', record))

    async def graph(record, values):
        budget = make_budget('graph_path', record)
        event = values['read']
        budget.tool()
        paths = event['graph_paths']
        action(record, '从样例读取图谱候选', 返回=paths)
        if not isinstance(paths, list) or any(not isinstance(p, list) or not p or not all(
                isinstance(node, str) and node.strip() for node in p) for p in paths):
            raise ValueError('图谱候选无效')
        data = record['input'] = {'事件': event['extraction'], '品种': event['variety'], '候选路径': paths}
        return await budget.call('graph', data, lambda raw: validate_analysis('graph', raw, paths))

    def eligible(values):
        result = values.get('event_judge')
        line = stages['release']['redline']
        return bool(result and type(line) is int and 0 <= line <= 100 and result['confidence'] >= line)

    def should_predict(step_input):
        args, links = resolve(contracts, 'relevance', values)
        yes = eligible(args) and args['event_judge']['related'] and 'graph_path' in args
        control('relevance', links, yes, {'红线': stages['release']['redline'], '相关': args.get('event_judge', {}).get('related'), '置信度': args.get('event_judge', {}).get('confidence'), '图谱可用': 'graph_path' in args})
        return yes

    def control(code, links, decision, params):
        row = trace[code] = dict(节点=code, 上游=links, input=params, output=decision, status='completed', 校验='已执行判断')
        action(row, '条件判断' if code == 'relevance' else '选择分支', 输入=params, 结果=decision)
        if notify:
            notify(code, row)

    async def trend(record, values):
        event = values['read']
        j = values['event_judge']
        history = event['trend_history'][:3]
        action(record, '从样例读取走势历史', 返回=history)
        data = record['input'] = {'事件': event['extraction'], '判别': j,
            '图谱': values['graph_path'], '历史': history}
        return await make_budget('initial_judge', record).call(
            'trend', data, lambda raw: validate_analysis('trend', raw, []))

    async def release(record, values):
        rule = stages['release']
        result = values.get('event_judge', {})
        record['input'] = {'红线': rule['redline'], '置信度': result.get('confidence'),
                           '风险': result.get('risk_level'), '类型': result.get('content_type')}
        action(record, '核对冻结放行规则与置信度', 规则=rule, 输入=record['input'], 达标=eligible(values))
        if not eligible(values):
            record['说明'] = '判别失败、红线缺失或未达标'
            return '待确认'
        if not result['related']:
            return '不研判'
        if 'initial_judge' not in values:
            record['说明'] = '图谱或走势未通过'
            return '待确认'
        u = Understanding(来源=result['source'], 报告名称=result['report_name'], 内容类型=result['content_type'],
            相关性结论='相关', 置信度=result['confidence'], 相关维度=result['relevance_dimensions'],
            相关性理由=result['reason'], 涉及主体=result['entities'], 话题=result['topic'], 读数=result['reading'])
        return destination(u, result['risk_level'], values['graph_path']['图谱位置'], rule)

    routes = {'待确认': 'needs_human', '不研判': 'rejected', '进研判': 'approved', '进研判并出快评': 'approved'}

    def select(step_input):
        args, links = resolve(contracts, 'release_route', values)
        branch = routes[args.get('release', '待确认')]
        control('release_route', links, branch, args)
        return branch

    async def route(record, values):
        record['input'] = routes[values['release']]
        return values['release']

    return Workflow(id='preview-' + req['request_id'], name='event-library-preview', telemetry=False,
        steps=[step('read', read), Parallel(step('event_judge', classify, 'classify'), step('graph_path', graph), name='prepare'),
               Condition(name='relevance', evaluator=should_predict, steps=[step('initial_judge', trend)]),
               step('release', release), Router(name='release_route', selector=select,
                   choices=[step('route', route, name) for name in ('approved', 'needs_human', 'rejected')])])


LABELS = {'read': '读取建档事件', 'event_judge': '事件判别', 'graph_path': '图谱定位与传导',
          'initial_judge': '走势初判', 'release': '检查放行规则', 'route': '模拟去向'}


async def run_preview(snap, client, invoke=sample_reply, *, contracts=None, notify=None):
    trace, values, labels, req, stages = {}, {}, LABELS, snap['request'], snap['stages']
    workflow = build_parallel(snap, client, trace, values, invoke=invoke, contracts=contracts, notify=notify)
    run = await workflow.arun(req['event_id'], stream=False)
    deliveries(trace)
    outcome = values.get('route', '待确认')
    steps = []
    for key, label in labels.items():
        rec = trace.get(key)
        state = '通过' if key in values else '失败' if rec else '跳过' if key == 'initial_judge' and 'release' in trace else '未执行'
        steps.append({'编号': key, '步骤': label, '状态': state, '记录': rec})
    return {'id': workflow.id, 'status': run.status.value.lower(), '业务状态': '模拟：' + outcome,
            '模拟去向': outcome, '正式写入': False, '步骤': steps, '通过步数': len(values),
            '受理参数': req, '规则快照': stages, '规则摘要': snap['digest'], '预演': True,
            '控制节点': [trace[k] for k in ('relevance', 'release_route') if k in trace]}
