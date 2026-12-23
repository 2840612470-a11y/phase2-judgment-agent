"""原生事件库并行预演。只接合成事件，不启动队列或写入业务数据。"""
import asyncio
import math
from datetime import date
from time import monotonic

from agno.workflow import Condition, Parallel, Router, Step, StepOutput, Workflow

from judgment_agent.core.execution_policy import ExecutionPolicy
from judgment_agent.core.snapshot import snapshot_digest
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
                raw = await asyncio.wait_for(self.invoke(code, data), self.policy.step_timeout_seconds)
                result = validate(raw)
            except (ValueError, TypeError, KeyError, TimeoutError) as exc:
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
    if not isinstance(candidates, list):
        raise ValueError('缺少候选查询证据')
    history = {}
    for item in candidates:
        key = item['id']
        if (not isinstance(key, str) or not key or key == eid or key in history or item['category'] != category
                or item['variety'] != event['variety'] or date.fromisoformat(item['date']) >= date.fromisoformat(src['时间'])):
            raise ValueError('候选身份、分类或时点不符')
        history[key] = item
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
    level, basis = await budget.call('risk', {'事件': src, '分类': category, '方向': direction,
        '均值绝对值': avg, '匹配': rows}, lambda raw: _risk(raw, avg))
    return dict(event_id=eid, business_version=event['version'], content_type=u.内容类型,
                related=u.相关性结论 == '相关', confidence=u.置信度, relevance_dimensions=u.相关维度,
                reason=u.相关性理由, entities=u.涉及主体, topic=u.话题, reading=u.读数, category=category,
                direction=direction, direction_reason=reason, similar_events=rows, risk_level=level,
                risk_reason=basis, source=u.来源, report_name=u.报告名称)


def build_parallel(snap, client, trace, values, *, invoke=None, live=None):
    from judgment_agent.runtime.event_trials import read_event
    if snapshot_digest({k: v for k, v in snap.items() if k != 'digest'}) != snap['digest']:
        raise ValueError('规则快照被修改')
    req, stages = snap['request'], snap['stages']
    if req['event_id'] != 'SAMPLE-CORN' or snap['tenant_id'] != 'demo':
        raise ValueError('仅允许合成事件')
    def make_budget(stage, record):
        return live.budget(stage, record) if live else PreviewBudget(stages[stage], record, invoke)
    labels = LABELS

    def step(key, fn, name=None):
        async def run(step_input):
            started = monotonic()
            record = trace[key] = {'status': 'running', 'name': labels[key]}
            if live:
                cached = await asyncio.to_thread(live.saved, key)
                if cached:
                    trace[key] = {**cached, '说明': '按原预算复用已校验步骤'}
                    values[key] = cached['output']
                    return StepOutput(content=trace[key])
            try:
                value = await fn(record)
                values[key] = value
                record.update(status='completed', 校验='通过', output=value)
            except Exception as exc:
                record.update(status='failed', 校验=str(exc) if type(exc) is ValueError else '输入或调用不合规')
            finally:
                record['duration_ms'] = round((monotonic() - started) * 1000)
            if live:
                await asyncio.to_thread(live.save, key, record)
            return StepOutput(content=record, stop=key == 'read' and key not in values,
                              success=key != 'read' or key in values)
        return Step(name=name or key, executor=run, max_retries=0)

    async def read(record):
        record['input'] = req
        if live:
            event = await asyncio.to_thread(live.read)
        else:
            event = await asyncio.to_thread(read_event, client, req['event_id'], req['business_version'])
        validate_source(event)
        return event

    async def classify(record):
        event = values['read']
        record['input'] = {'事件': event['extraction'], '品种': event['variety']}
        record['说明'] = '08 理解、04 分类、05 方向 → 06 匹配（明确空候选跳过）→ 07 风险'
        return await judge(event, make_budget('event_judge', record))

    async def graph(record):
        budget = make_budget('graph_path', record)
        event = values['read']
        if live:
            paths = await budget.query('graph_candidates')
        else:
            budget.tool()
            paths = event['graph_paths']
        if not isinstance(paths, list) or any(not isinstance(p, list) or not p or not all(
                isinstance(node, str) and node.strip() for node in p) for p in paths):
            raise ValueError('图谱候选无效')
        data = record['input'] = {'事件': event['extraction'], '品种': event['variety'], '候选路径': paths}
        return await budget.call('graph', data, lambda raw: validate_analysis('graph', raw, paths))

    def eligible():
        result = values.get('event_judge')
        line = stages['release']['redline']
        return bool(result and type(line) is int and 0 <= line <= 100 and result['confidence'] >= line)

    def should_predict(step_input):
        return eligible() and values['event_judge']['related'] and 'graph_path' in values

    async def trend(record):
        event = values['read']
        j = values['event_judge']
        history = await asyncio.to_thread(live.history, j) if live else event['trend_history'][:3]
        data = record['input'] = {'事件': event['extraction'], '判别': j,
            '图谱': values['graph_path'], '历史': history}
        return await make_budget('initial_judge', record).call(
            'trend', data, lambda raw: validate_analysis('trend', raw, []))

    async def release(record):
        rule = stages['release']
        result = values.get('event_judge', {})
        record['input'] = {'红线': rule['redline'], '置信度': result.get('confidence'),
                           '风险': result.get('risk_level'), '类型': result.get('content_type')}
        if not eligible():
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
        return routes[values.get('release', '待确认')]

    async def route(record):
        record['input'] = select(None)
        return values.get('release', '待确认')

    if live:
        return live.assemble({'read': step('read', read), 'classify': step('event_judge', classify, 'classify'),
            'graph_path': step('graph_path', graph), 'initial_judge': step('initial_judge', trend),
            'release': step('release', release), **{k: step('route', route, k) for k in routes.values()}},
            should_predict, select)
    return Workflow(id='preview-' + req['request_id'], name='event-library-preview', telemetry=False,
        steps=[step('read', read), Parallel(step('event_judge', classify, 'classify'), step('graph_path', graph), name='prepare'),
               Condition(name='relevance', evaluator=should_predict, steps=[step('initial_judge', trend)]),
               step('release', release), Router(name='release_route', selector=select,
                   choices=[step('route', route, name) for name in ('approved', 'needs_human', 'rejected')])])


LABELS = {'read': '读取建档事件', 'event_judge': '事件判别', 'graph_path': '图谱定位与传导',
          'initial_judge': '走势初判', 'release': '检查放行规则', 'route': '模拟去向'}


async def run_preview(snap, client, invoke=sample_reply):
    trace, values, labels, req, stages = {}, {}, LABELS, snap['request'], snap['stages']
    workflow = build_parallel(snap, client, trace, values, invoke=invoke)
    run = await workflow.arun(req['event_id'], stream=False)
    outcome = values.get('route', '待确认')
    steps = []
    for key, label in labels.items():
        rec = trace.get(key)
        state = '通过' if key in values else '失败' if rec else '跳过' if key == 'initial_judge' and 'release' in trace else '未执行'
        steps.append({'编号': key, '步骤': label, '状态': state, '记录': rec})
    return {'id': workflow.id, 'status': run.status.value.lower(), '业务状态': '模拟：' + outcome,
            '模拟去向': outcome, '正式写入': False, '步骤': steps, '通过步数': len(values),
            '受理参数': req, '规则快照': stages, '规则摘要': snap['digest'], '预演': True}
