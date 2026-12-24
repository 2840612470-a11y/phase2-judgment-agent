"""Local, offline vertical slice. Run from repository root with backend/app on PYTHONPATH."""
import asyncio
import json
from copy import deepcopy
from time import perf_counter
from uuid import uuid4

from agno.workflow import Workflow, Parallel, Step, StepOutput
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed_data import SEED_MODELS, SEED_AGENTS, build_flow_v1_graph
from judgment_agent.agents.factory import build_agent
from judgment_agent.runtime.executor import AGENT_CONTRACTS
from judgment_agent.models.offline import offline_output
from judgment_agent.validators.contracts import validate_node_output
from judgment_agent.validators.mapping import check_write_fields
from judgment_agent.workflows.rules import RULES, RuleContext


class LocalBusiness:
    def __init__(self, event, fault):
        self.groups = dict(event=event, snapshot={}, task={}, topics=[], analyst_plan=[],
                           analyst_results={}, dispatch_log=[], evaluation=[])
        self.fault = fault

    def create_task(self, **params):
        self.groups['task'] = dict(params, task_id='T-' + uuid4().hex[:8], persisted=False)
        return deepcopy(self.groups['task'])

    def read_baseline(self, **params):
        baseline = dict(indicators={} if self.fault else {'C51': '2380 元/吨'},
                        split_limit=2, source='SYNTHETIC')
        self.groups['snapshot'] = baseline
        return deepcopy(baseline)

    def read_form(self, task_id, business_version):
        task = self.groups['task']
        if (task_id, business_version) != (task['task_id'], task['business_version']):
            raise ValueError('任务版本不匹配')
        return {'groups': deepcopy(self.groups), 'persisted': False}

    def write(self, key, fields):
        check_write_fields(fields)
        stored = self.groups['analyst_results'].setdefault(key, deepcopy(fields))
        if stored != fields:
            raise ValueError('单元内容冲突')


async def run(rows, fault=False, notify=None):
    rid = uuid4().hex[:12]
    event = {'event_id': 'EVT-CORN-001', 'title': '玉米到港量下降'}
    sink = LocalBusiness(event, fault)
    g = sink.groups
    out = {}
    state = {'business_version': 'v1'}
    ctx = RuleContext(rid, 'demo', event['event_id'], 'offline', 'zh', state, out, sink)
    nodes = {n['id']: n for n in build_flow_v1_graph()['nodes']}
    specs = {s['agent_code']: s for s in SEED_AGENTS}
    models = {(m['code'], m['version']): m for m in SEED_MODELS if m['provider'] == 'offline'}
    config = AppConfig()
    failures = []

    def step(code, label, parents=(), unit=None):
        node = nodes[code]
        key = unit['unit_key'] if unit else code
        role = (unit or node).get('agent')

        async def execute(step_input):
            if failures:
                return StepOutput(content=failures[0], success=False, stop=True)
            started = perf_counter()
            data = {p: out[p] for p in parents}
            if code in ('classify', 'graph_path'):
                data.update(event)
            if code in ('split_topics', 'analyst_units'):
                data['baseline'] = out['read_baseline']['baseline']
            if unit:
                data.update(unit)
                data['topic'] = next(t for t in g['topics'] if t['topic_no'] == unit['topic_no'])
            if code in ('assemble_forms', 'cross_review'):
                data['groups'] = deepcopy(g)
            row = dict(id=key, label=label, role=role or node.get('function', '报到样例'),
                       status='running', input=deepcopy(data), parents=list(parents))
            rows.append(row)
            if notify:
                notify(deepcopy(row))
            try:
                if role:
                    raw = specs[role]
                    model = models[raw['model_code'], raw['model_version']]
                    from judgment_agent.skills.resolver import package_digest
                    spec = dict(raw, model=model, capabilities=[],
                                skill_digests={key: package_digest(key) for key in raw['skills']})
                    answer = offline_output(role, scenario='default', inputs=data)
                    agent = build_agent(spec, tenant_id='demo', user_id='local', run_id=rid,
                                        config=config, grants=frozenset(), role=role,
                                        outputs={'default': json.dumps(answer, ensure_ascii=False)})
                    reply = await agent.arun(json.dumps(data, ensure_ascii=False))
                    contract = AGENT_CONTRACTS.get(role)
                    result = validate_node_output(contract, reply.content) if contract else json.loads(reply.content)
                    row['model'] = model['model_id']
                    if unit:
                        fields = result['fields']
                        if any(fields[k] != unit[k] for k in ('topic_no', 'analyst_id')):
                            raise ValueError('分析结果不属于本单元')
                        sink.write(key, fields)
                        form = sink.read_form(g['task']['task_id'], 'v1')
                        if form['groups']['analyst_results'].get(key) != fields:
                            raise ValueError('回读不一致')
                        result['verified'] = True
                elif code == 'collect_reports':
                    state['reports'] = [{'agent': a, 'analyst_id': a.split('_')[0] + '_1'}
                                        for a in ('market_analyst', 'data_analyst')]
                    result = {'reports': state['reports']}
                else:
                    result = RULES[node['function']](ctx, node.get('params') or {})
                if code == 'split_topics':
                    g['topics'] = result['topics']
                if code == 'plan_assignment':
                    g['analyst_plan'] = result['units']
                    if {u['topic_no'] for u in result['units']} != {t['topic_no'] for t in g['topics']}:
                        raise ValueError('必需题未覆盖')
                if code == 'release_gate' and result['decision'] != 'approved':
                    raise ValueError('未自动放行：' + result['decision'])
                if code == 'check_card' and result['decision'] != 'pass':
                    raise ValueError('待改卡，不允许交接')
                out[key] = result
                g['dispatch_log'].append(key)
                row.update(status='done', output=result)
                return StepOutput(content=result)
            except Exception as exc:
                failures.append(f'{label}: {exc}')
                row.update(status='failed', error=failures[-1])
                return StepOutput(content=failures[-1], success=False, stop=True)
            finally:
                row['ms'] = round((perf_counter() - started) * 1000, 1)
                if notify:
                    notify(deepcopy(row))
        return Step(name=key, executor=execute)

    async def segment(name, steps, expected):
        flow = Workflow(name=name, steps=steps, telemetry=False)
        await flow.arun(input=event)
        if failures or expected not in out:
            raise RuntimeError(failures[0] if failures else f'{name} 未完成')

    try:
        await segment('事件研判', [
            Parallel(step('classify', '事件判别'), step('graph_path', '图谱传导'), name='事件并行'),
            step('initial_judge', '走势初判', ['classify', 'graph_path']),
            step('release_gate', '规则放行', ['initial_judge']),
            step('ensure_task', '创建任务', ['release_gate']),
            step('read_baseline', '读取底数', ['ensure_task']),
            step('split_topics', '拆分题目', ['read_baseline']),
            step('collect_reports', '分析师报到 · 模拟', ['split_topics']),
            step('plan_assignment', '分派任务', ['split_topics', 'collect_reports'])
        ], 'plan_assignment')
        units = g['analyst_plan']
        branches = [step('analyst_units', ('市场' if u['agent'] == 'market_analyst' else '数据') +
                         f"分析师 · 题 {u['topic_no']} · 回填回读", ['plan_assignment'], u) for u in units]
        await segment('分析与交叉研判', [Parallel(*branches, name='分析师并行'),
            step('assemble_forms', '八组表单汇合', [u['unit_key'] for u in units]),
            step('cross_review', '交叉研判出卡', ['assemble_forms']),
            step('check_card', '核对判断卡', ['cross_review']),
            step('finalize_handoff', '定稿 · 交接预览', ['check_card'])], 'finalize_handoff')
        return dict(run_id=rid, status=out['finalize_handoff']['handoff_status'], published=False, groups=g)
    except Exception as exc:
        return dict(run_id=rid, status='failed', error=str(exc), published=False)


app = FastAPI(docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])


@app.post('/trace')
async def trace(fault: bool = False):
    async def events():
        queue = asyncio.Queue()
        async def worker():
            try:
                result = await run([], fault, queue.put_nowait)
            except Exception as exc:
                result = {'status': 'failed', 'error': str(exc)}
            queue.put_nowait({'result': result})
        task = asyncio.create_task(worker())
        try:
            while True:
                item = await queue.get()
                yield json.dumps(item, ensure_ascii=False) + '\n'
                if 'result' in item:
                    break
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return StreamingResponse(events(), media_type='application/x-ndjson')
