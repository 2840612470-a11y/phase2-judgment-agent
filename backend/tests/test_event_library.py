import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from demo.business_service.public_api import routes
from judgment_agent.workflows.event_library import Understanding, matches, build_event_workflow


ANSWER = {'来源': 'N', '报告名称': '测试', '内容类型': '数据型', '相关性结论': '相关', '置信度': 88,
          '相关维度': ['获取难度'], '相关性理由': '测试理由', '涉及主体': [], '话题': '测试事项', '读数': ''}


@pytest.mark.parametrize('patch', [{'置信度': True}, {'置信度': 49}, {'置信度': 101}, {'相关维度': []},
                                   {'相关性结论': '不相关'}, {'相关维度': ['未知']}])
def test_invalid_understanding(patch):
    with pytest.raises(ValueError):
        Understanding.model_validate({**ANSWER, **patch})


def test_matches():
    assert matches('E', ['A'], [['E', 'A', 80, 80, 80, 80]])[0]['等级'] == '高'
    for bad in [[], [['E', 'A', True, 90, 70, 90]], [['E', 'B', 1, 2, 3, 4]]]:
        with pytest.raises(ValueError):
            matches('E', ['A'], bad)


def test_request_lookup():
    from unittest.mock import MagicMock
    from uuid import uuid4
    from judgment_agent.runtime.event_trials import event_routes
    from judgment_agent.workflows.event_library import NAMES

    request_id = uuid4()
    rid = 'event-' + request_id.hex
    request = dict(request_id=str(request_id), flow_code='event-library', event_id='SAMPLE-CORN', business_version='v1')
    frozen = dict(mode='event_library', request=request, rules={'tenant_id': 'demo'}, prompt_digest='digest')
    job = dict(status='completed', payload={'frozen': frozen})
    db = MagicMock()
    sql = db.return_value.__enter__.return_value.execute.return_value
    records = [{'step_name': key, 'content': {'status': 'completed', '校验': '通过'}, 'success': True} for key in NAMES]
    sql.fetchone.return_value = {'steps': records}
    app = FastAPI()
    app.include_router(event_routes(None, db, None, None, lambda key: job if key == rid else None, 'demo-event-library'))
    c = TestClient(app)
    path = f'/event-library/requests/{request_id}'
    assert c.get(path).json()['通过步数'] == 8
    assert c.get(path).json() == c.get('/event-library/runs/' + rid).json()
    records[2]['success'] = False
    del records[3:]
    data = c.get(path).json()
    assert data['业务状态'] == '待确认' and data['失败步骤'] == ['事件分类']
    assert data['步骤'][3]['状态'] == '未执行（前序中止）'
    sql.fetchone.return_value = None
    assert c.get(path).json()['业务状态'] == '记录不完整'
    job['status'] = 'queued'
    assert c.get(path).json()['业务状态'] == '排队中'
    assert c.get('/event-library/requests/' + str(uuid4())).status_code == 404
    frozen['rules']['tenant_id'] = 'other'
    assert c.get(path).status_code == 404


def test_service_boundary():
    app = FastAPI()
    app.include_router(routes(None, 'test'))
    c = TestClient(app)
    assert c.get('/demo/event-library/rules').status_code == 403
    c.headers['Authorization'] = 'Bearer test'
    assert c.get('/demo/event-library/rules').json()['module'] == 'event_library'
    assert c.get('/demo/events/EVT-CORN-001/versions/v2').status_code == 404


def test_graph_and_trend_contracts():
    from judgment_agent.workflows.event_library import validate_analysis
    with pytest.raises(ValueError):
        validate_analysis('graph', {'图谱位置': ['伪造'], '传导分析': '说明', '影响路径': []}, [])
    with pytest.raises(ValueError):
        validate_analysis('trend', {'走向': '无法判断', '把握': '低', '最可能结果': '', '依据': [], '关注信号': []}, [])


def test_release_order():
    from judgment_agent.workflows.event_library import destination
    rules = {'redline': 88, 'matrix': {'高风险': ['进研判并出快评', '进研判'], '中风险': ['进研判', '不研判']}}
    data = Understanding.model_validate(ANSWER)
    assert destination(data, '中风险', [], rules) == '不研判'
    assert destination(data, '高风险', [], rules) == '待确认'
    assert destination(data, '高风险', ['节点'], rules) == '进研判'
    assert destination(data, '高风险', ['节点'], {**rules, 'redline': None}) == '待确认'


def test_flow():
    source = {'来源': 'N', '报告名称': '测试', '事件类型': '数据型', '时间': '2026-01-01',
              '事件本身': '测试', '事件分析': '分析', '事件对行情的影响': '测试影响'}
    event = {'event_id': 'E', 'version': 'v1', 'tenant_id': 'demo', 'extraction': source,
             'variety': '玉米', 'variety_code': 'C', 'candidates': [], 'graph_paths': [], 'trend_history': []}
    async def invoke(code, prompt):
        classified = {**ANSWER, '对应节点': '玉米-供给'}
        classified['事件类型'] = classified.pop('内容类型')
        return {'08': [ANSWER], '04': [classified],
                'graph': {'图谱位置': [], '影响路径': [], '传导分析': '未定位'},
                'trend': {'走向': '无法判断', '把握': '低', '最可能结果': '', '依据': ['甲','乙'], '关注信号': ['一','二','三']},
                '05': {'id': 'E', '方向': 'NEUTRAL'}, '07': {'id': 'E', '风险等级': '中风险', '依据': '测试'}}[code]
    trace = {}
    workflow = build_event_workflow('local', None, lambda: event, invoke, {k: k for k in ('04','05','06','07','08','graph','trend')}, trace)
    assert not trace
    result = asyncio.run(workflow.arun('E', stream=False))
    assert result.status.value.upper() == 'COMPLETED'
    assert trace['07']['output']['风险等级'] == '中风险'
    assert trace['06']['output'] == []
    assert '测试影响' in json.dumps(trace['04']['input'], ensure_ascii=False)
