"""Bind the frozen corn demo rows to Agno primitives, without a second scheduler."""
import asyncio
from time import monotonic

from agno.workflow import Condition, HumanReview, Parallel, Router, Step, StepOutput, Workflow

from judgment_agent.core.public_config import ordered
from judgment_agent.workflows.analyst_execution import collect_reports, execute_plan

FORMATS = {
    'event_judge': '仅返回 JSON，relevant 为布尔值，reason 说明是否涉及玉米。仅依据所给材料，未提供的技能不得声称调用。',
    'graph_path': '仅返回 JSON，path 为非空传导路径字符串数组。',
    'initial_judge': '仅返回 JSON，trend 为走势说明，decision 只能为 approve（相关且证据充分）、human_confirm（需复核）、reject（无需研判）。',
    'cross_review': '仅返回 JSON，summary 为非空判断，references 为非空数组，逐字复制 analyst_results 中已输出的完整键名（如 data_analyst:Q1），不是指标编号。',
    'check_card': '仅返回 JSON，decision 为 pass 或 revise，reason 为核对意见。',
    'revise_card': '仅返回 JSON，summary 为非空判断，references 为原卡引用键名数组。',
}


class DebugForms:
    """One run only. No DB, HTTP writes or real receipts."""
    def __init__(self, rid, snap):
        self.rid = rid
        self.groups = {'event': snap['event'], 'snapshot': snap['snapshot'], 'task': {}, 'topics': {},
                       'analyst_plan': {}, 'analyst_results': {}, 'dispatch_log': [], 'evaluation': []}

    def create_task(self, **scope):
        self.groups['task'] = {**scope, 'task_id': 'dry-' + self.rid}
        return self.groups['task']

    def read_baseline(self, **scope):
        return self.groups['snapshot']

    def read_form(self, task_id, *, business_version):
        from copy import deepcopy
        return {**self.groups['task'], 'groups': deepcopy(self.groups)}

    def save_stage(self, task, stage, data):
        if stage == 'assignment':
            self.groups.update(data)
        elif stage == 'handoff':
            self.groups['evaluation'] = [data]
        else:
            raise ValueError('未知调试阶段')

    def submit_verified(self, *, unit_key, fields, **scope):
        self.groups['analyst_results'][unit_key] = fields
        return 'preview'


def validate_card(card, results):
    refs = card.get('references')
    if (not isinstance(card.get('summary'), str) or not card['summary'].strip()
            or not isinstance(refs, list) or not refs
            or any(not isinstance(k, str) or results.get(k, {}).get('status') != '已输出' for k in refs)):
        raise ValueError('判断卡格式或引用无效')
    return {'summary': card['summary'], 'references': refs}


def assemble(rid, snap, store, live, invoke, plugins, client, split, fetch, *, projection=None):
    rows = ordered(snap['nodes'])
    values = {'event': snap['event']}
    scope = {'event_id': values['event']['event_id'], 'business_version': values['event']['version']}

    async def read():
        form = await asyncio.to_thread(client.read_form, values['task']['task_id'], business_version='v1')
        if any(form.get(k) != v for k, v in values['task'].items()):
            raise ValueError('回读身份不一致')
        return form['groups']

    async def persist(unit, answer):
        key = unit['unit_key']
        fields = {**answer, 'topic_no': int(unit['topic'][1:]), 'analyst_id': unit['analyst']}
        receipt = 'demo-EVT-CORN-001-v1-r1-' + key.replace(':', '-') + '-analysis'
        status = await asyncio.to_thread(client.submit_verified, task_id=values['task']['task_id'],
                                         business_version='v1', unit_key=key, fields=fields, idempotency_key=receipt)
        live['write/' + key] = {'status': status, 'receipt': None if status == 'preview' else receipt, 'fields': fields}

    async def task(data):
        if data['approval'] is not True:
            raise ValueError('未放行')
        return await asyncio.to_thread(client.create_task, **scope)

    async def baseline(data):
        result = await asyncio.to_thread(client.read_baseline, task_id=data['task']['task_id'], **scope)
        if result != snap['snapshot']:
            raise ValueError('快照已变化')
        return result

    async def report(data):
        collected = await collect_reports(plugins, data['topics'], data['snapshot']['indicators'], invoke)
        values['_plan'] = collected['plan']
        return collected['reports']

    async def plan(data):
        assignment = values['_plan']
        if not assignment['units']:
            raise ValueError('无可执行认领，禁止汇合')
        batch = {'topics': data['topics'], 'analyst_plan': assignment, 'dispatch_log': [data['reports']]}
        await asyncio.to_thread(client.save_stage, values['task'], 'assignment', batch)
        actual = await read()
        if any(actual[k] != v for k, v in batch.items()):
            raise ValueError('冻结计划回读不一致')
        return assignment

    async def units(data):
        result = await execute_plan(values['topics'], invoke, reports=values['reports'],
                                    plan=data['analyst_plan'], persist=persist)
        return result['results']

    async def forms(data):
        groups = await read()
        if len(groups) != 8 or set(groups['analyst_results']) != set(values['analyst_results']):
            raise ValueError('表单缺少结果')
        for key, answer in values['analyst_results'].items():
            if any(groups['analyst_results'][key].get(k) != v for k, v in answer.items()):
                raise ValueError('汇合回读不一致')
        return groups

    async def handoff(data):
        result = {'handoff_status': 'READY_FOR_REPORT', 'published': False, **data}
        await asyncio.to_thread(client.save_stage, values['task'], 'handoff', result)
        if (await read())['evaluation'] != [result]:
            raise ValueError('交接回读不一致')
        return result

    functions = {'ensure_task': task, 'read_baseline': baseline, 'report': report, 'freeze_plan': plan,
                 'analysis': units, 'assemble_forms': forms, 'handoff': handoff}

    def callback_name(kind, stage):
        if kind == 'Condition':
            return 'evaluate(step_input)'
        if kind == 'Router':
            return 'selector(step_input)'
        if stage in functions:
            return functions[stage].__name__ + '(data)'
        if kind == 'Step':
            return 'invoke(stage, role, payload)' if stage in FORMATS or stage == 'split_topics' else 'resolve(stage, data, trace)'
        return None

    async def resolve(stage, data, trace):
        if stage in functions:
            return await functions[stage](data)
        if stage in ('approve', 'human_confirm'):
            return True
        if stage == 'stop':
            return {'terminated': True, 'published': False}
        if stage == 'candidates':
            return list(plugins)
        if stage == 'join_units':
            return {k: v['status'] for k, v in data['analyst_results'].items()}
        if stage == 'validate_card':
            return validate_card(data.get('revision', data['card']), values['analyst_results'])
        if stage == 'event_judge':
            data['C51'] = await fetch()
        raw = await invoke(stage, '', data)
        if stage == 'split_topics':
            return split(raw, values['snapshot']['split_limit'])
        def check(rule, passed, message):
            trace['checks'].append({'rule': rule, 'passed': passed})
            if not passed:
                raise ValueError(message)

        if stage == 'event_judge':
            check('relevant 必须为布尔值（不接受数字或字符串）',
                  isinstance(raw, dict) and type(raw.get('relevant')) is bool, '判别结果非法')
        elif stage == 'graph_path':
            check('path 不为空', isinstance(raw, dict) and bool(raw.get('path')), '传导路径为空')
        elif stage == 'initial_judge':
            check('decision 属于 approve / reject / human_confirm',
                  isinstance(raw, dict) and raw.get('decision') in ('approve', 'reject', 'human_confirm'), '放行结果非法')
        elif stage == 'check_card':
            check('decision 属于 pass / revise',
                  isinstance(raw, dict) and raw.get('decision') in ('pass', 'revise'), '核对结果非法')
        return raw

    def children(parent, slot='steps'):
        group = []
        for row in rows:
            if row['parent_code'] != parent or row['slot'] != slot:
                continue
            obj = bind(row)
            group.append(obj)
            if projection is not None:
                stage = row['config'].get('binding', {}).get('stage', obj.name)
                projection[obj.name] = {'type': type(obj).__name__, 'name': obj.name,
                                        'target': stage, 'callback': callback_name(row['node_type'], stage),
                                        'max_retries': getattr(obj, 'max_retries', None)}
        return group

    def bind(row):
        name, kind = row['node_code'], row['node_type']
        cfg, contract = row['config'], row['contract']
        stage = cfg.get('binding', {}).get('stage', name)
        if kind == 'Parallel':
            return Parallel(*children(name), name=name)
        if kind == 'Condition':
            def evaluate(step_input):
                if stage == 'relevant':
                    return values['classification']['relevant']
                if stage == 'needs_revision':
                    return values['check_result']['decision'] == 'revise'
                raise ValueError('未知条件')
            return Condition(name=name, evaluator=evaluate, steps=children(name), else_steps=children(name, 'else_steps') or None)
        if kind == 'Router' and stage == 'release':
            def selector(step_input):
                return values['trend']['decision']
            return Router(name=name, choices=children(name, 'choices'), selector=selector)
        if kind != 'Step' or stage not in {*functions, *FORMATS, 'approve', 'human_confirm', 'stop', 'candidates',
                                            'join_units', 'validate_card', 'split_topics'}:
            raise ValueError('未授权的节点绑定')

        async def run(step_input):
            trace = live[name] = {'name': row['node_name'], 'status': 'running'}
            started = monotonic()
            try:
                data = {k.rstrip('?'): values[k.rstrip('?')] for k in contract['inputs']
                        if not k.endswith('?') or k[:-1] in values}
                trace.update(input=dict(data), callback=callback_name(kind, stage), checks=[])
                result = await resolve(stage, data, trace)
                values[contract['output']] = result
                trace.update(status='completed', output=result)
                return StepOutput(content=result, stop=stage == 'stop')
            finally:
                if trace['status'] == 'running':
                    trace['status'] = 'failed'
                trace['duration_ms'] = round((monotonic() - started) * 1000)

        return Step(name=name, executor=run, max_retries=0,
                    human_review=HumanReview(on_error='fail', **cfg.get('human_review', {})))

    return Workflow(id=rid, name='corn-judgment', db=store, telemetry=False, steps=children(None))
