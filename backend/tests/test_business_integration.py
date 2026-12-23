import pytest
from judgment_agent.runtime.trial_runtime import arrival_path
from judgment_agent.tools.business_http import BusinessHttpError, verify_unit


def test_arrival_contract():
    cfg = {'method':'GET','path':'/demo/arrivals/{event_id}','service':'business','binding':'event_id','parameter':'event_id'}
    assert arrival_path(cfg) == '/demo/arrivals/EVT-CORN-001'
    for key, value in [('method','POST'), ('path','https://example.org'), ('binding','url')]:
        with pytest.raises(ValueError):
            arrival_path({**cfg,key:value})


def test_timeout_after_commit(monkeypatch):
    from judgment_agent.tools.business_http import BusinessHttpClient

    client = BusinessHttpClient('http://127.0.0.1', 'fixture')
    calls = []
    fields = {'summary': '结论'}
    identity = {'task_id': 'T', 'business_version': 'v1'}
    receipt = {**identity, 'receipt_id':'K', 'unit_key':'U', 'fields':fields}

    def post(**kwargs):
        calls.append(kwargs)
        raise BusinessHttpError('timeout')

    monkeypatch.setattr(client, 'write_analysis', post)
    monkeypatch.setattr(client, 'lookup_receipt', lambda key: receipt if calls else None)
    monkeypatch.setattr(client, 'read_form', lambda *a, **kw: {**identity, 'groups': {'analyst_results': {'U':fields} if calls else {}}})
    try:
        for status in ['recovered', 'reused']:
            assert client.submit_verified(**identity, unit_key='U', fields=fields, idempotency_key='K') == status
        assert len(calls) == 1
    finally:
        client.close()


def test_receipt_states():
    unit = 'market_analyst:Q1'
    fields = {'summary':'结论'}
    receipt = {'unit_key':unit,'fields':fields,'receipt_id':'K'}
    assert verify_unit(None, {}, 'K', unit, fields) is False
    assert verify_unit(receipt, {unit:fields}, 'K', unit, fields) is True
    for r, data in [(receipt, {}), (None, {unit:fields}), (receipt,{unit:{}}), ({}, {})]:
        with pytest.raises(BusinessHttpError):
            verify_unit(r, data, 'K', unit, fields)
