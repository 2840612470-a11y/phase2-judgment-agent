from unittest.mock import Mock
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from demo.business_service.public_api import routes
from judgment_agent.tools.business_http import BusinessHttpClient


def test_methods():
    from judgment_agent.runtime.business_console import catalog, dispatch
    service = BusinessHttpClient('http://testserver', 'test')
    service.close()
    app = FastAPI()
    app.include_router(routes(None, 'test'))
    with TestClient(app, headers={'Authorization':'Bearer test'}) as http:
        service._client = http
        methods = {m['name']: m for m in catalog()}
        assert not methods['create_task']['enabled'] and 'close' not in methods
        for name in ('http_get', 'create_task', '_request', 'save_stage'):
            with pytest.raises(ValueError):
                dispatch(service, name, {})
        for name in ('event_version', 'history_candidates', 'graph_candidates', 'market_history', 'batch_rules'):
            data = dispatch(service, name, methods[name]['example'])
            assert data['status'] == 200 and 'Authorization' not in str(data)
        with pytest.raises(ValueError):
            dispatch(service, 'event_version', {'event_id': '../tasks', 'version':'v1'})
        history = service.history_candidates('SAMPLE-CORN','v1','供给')
        assert history and 'price_chg_7d_aft' not in history[0]
        assert service.market_history('SAMPLE-CORN','v1',[history[0]['id']])[0]['price_chg_7d_aft'] == 1.8
        assert service.write_requests == 0


def test_restart_budget():
    from contextlib import nullcontext
    from judgment_agent.runtime.event_live import Ledger, ExecutionPolicy
    state = dict(calls={}, tools={})
    def restart():
        ledger = Ledger(None, 'test')
        ledger.edit = lambda: nullcontext(state)
        return ledger
    policy = ExecutionPolicy(max_steps=1)
    restart().reserve('s','judge','a',policy)
    with pytest.raises(ValueError):
        restart().reserve('s','judge','a',policy)
    restart().finish('s','judge','ok',42)
    assert restart().reserve('s','judge','a',policy)['value'] == 42
    with pytest.raises(ValueError):
        restart().reserve('s','risk','b',policy)
    with pytest.raises(ValueError):
        restart().reserve('s','judge','changed',policy)


def test_real_adapter():
    from judgment_agent.runtime.event_live import checked_contracts
    from judgment_agent.workflows.event_parallel import preview_contracts
    from judgment_agent.runtime.event_queue import Submission
    nodes = [dict(node_code=k, contract={}) for k in preview_contracts()]
    assert checked_contracts(nodes, 2) is None
    with pytest.raises(ValueError):
        checked_contracts(nodes[:-1], 2)
    with pytest.raises(ValueError):
        checked_contracts(nodes, 3)
    with pytest.raises(ValueError):
        Submission(request_id=uuid4(), version=2)
