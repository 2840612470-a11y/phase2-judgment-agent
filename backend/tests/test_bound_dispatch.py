from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import httpx
import pytest
from test_resource_bindings import DB
from test_workflow_admission import admission, node
from judgment_agent.runtime.bound_step import build_workflow
from judgment_agent.runtime.event_live import Ledger
from judgment_agent.core.snapshot import snapshot_digest


def memory(snap):
    state = dict(snapshot=snap, digest=snapshot_digest(snap), calls={}, tools={}, steps={}, http=[])
    class Memory(Ledger):
        @contextmanager
        def edit(self, write=True):
            yield state
    return Memory(None, 'run')


@pytest.mark.asyncio
async def test_native_stop_does_not_run_downstream():
    rows = [node('select_path', 1, kind='Router'), node('yes', 1, parent='select_path', slot='choices'),
            node('no', 2, parent='select_path', slot='choices'), node('next', 2, ['yes'])]
    plans = {}
    for row in rows:
        row['config']['binding']['source'] = 'function'
        plans[row['node_code']] = dict(binding=row['config']['binding'])
    rows[2]['config']['stop'] = True
    ledger = memory(dict(tree=rows,plans=plans,request={},tenant_id='t',flow_code='flow'))
    calls = []
    def function(snap, row, plan):
        async def invoke(data):
            calls.append(row['node_code'])
            return {'ok':True}
        return invoke
    services = SimpleNamespace(tenant_id='t',binding_grants={('m','s'):'function'},function=function,
                               decision=lambda *args:lambda data:('no',[]))
    result = await build_workflow(ledger,ledger.get()['digest'],None,None,services).arun('go', stream=False)
    assert calls == ['no'] and 'next' not in ledger.get()['steps']
    assert result.status.value.lower() == 'completed'


@pytest.mark.asyncio
async def test_dynamic_analysts(admission):
    freeze, services, stage, rows = admission
    rows.pop()
    rows[0]['config']['binding']['source'] = 'analyst'
    services.binding_grants = {('m','s'):'analyst'}
    stage.pop('agent_ref')
    stage.update(agent_refs=[dict(id=i,version=4) for i in ['a','b']])
    services.grants = lambda *args:dict(tenant='t',category='c',module='m',permitted={'opaque'},
                                        allowed_agents={'a','b'},allowed_skills=set())
    services.validate = lambda *args:lambda value, evidence: value['ok']
    services.prompt = lambda *args:'respond'
    units = [dict(unit_key=str(i), agent_ref=dict(id=a,version=4), input={'task':i}) for i,a in enumerate(['a','b','a'])]
    services.units = lambda *args:units
    services.batch_size = 2
    sent = []
    def respond(req):
        sent.append(req)
        return httpx.Response(200,json=dict(id='x',object='chat.completion',created=1,model='provider-name',choices=[dict(index=0,message=dict(role='assistant',content='{"ok":true}'),finish_reason='stop')]))
    services.model = lambda *args:dict(model_id='provider-name',api_key='test-only',base_url='https://example.invalid/v1',transport=httpx.MockTransport(respond))
    snap = freeze()
    async def run(ledger):
        return await build_workflow(ledger,ledger.get()['digest'],lambda:nullcontext(DB()),None,services).arun('go',stream=False)
    ledger = memory(snap)
    for i in range(2):
        result = await run(ledger)
        assert result.status.value.lower() == 'completed'
    assert len(sent)==3 and set(ledger.get()['steps']['first']['output'])=={'0','1','2'}
    units[-1]['agent_ref']['version'] = 9
    other = memory(snap)
    try:
        await run(other)
    except (ValueError, RuntimeError):
        pass
    assert len(sent)==3 and other.get()['steps']['first']['status']=='failed'


@pytest.mark.asyncio
async def test_worker_records_only_verified_business_write():
    row = node('write', 1, ['request'])
    binding = row['config']['binding']
    binding['source'] = 'function'
    plan = dict(binding=binding, write=True)
    snap = dict(tree=[row],plans={'write':plan},request={'event_id':'e','business_version':'b'},
                tenant_id='t',flow_code='f')
    ledger = memory(snap)
    sent = []
    async def fn(data):
        return {'item':1}
    async def lookup(key):
        if not sent:
            return {'status':'absent'}
        return dict(receipt_id=key, status='committed',digest=snapshot_digest(sent[0]))
    async def submit(key, data):
        sent.append(data)
    async def read(key):
        return sent[0]
    services = SimpleNamespace(tenant_id='t',binding_grants={('m','s'):'function'},function=lambda *a:fn,
        write_grants={('m','s')},writer=lambda *a:(lookup,submit,read))
    for _ in range(2):
        await build_workflow(ledger,ledger.get()['digest'],None,None,services).arun('go',stream=False)
    assert sent == [{'item':1}]
    assert ledger.get()['steps']['write']['receipt']['verified'] is True


@pytest.mark.asyncio
async def test_receipt_unknown_or_mismatch_cannot_resend():
    from judgment_agent.runtime.bound_dispatch import verified_write
    sent = []
    saved = {}
    async def submit(key, data):
        sent.append(key)
        saved[key] = dict(receipt_id=key, digest=snapshot_digest(data), status='committed')
        raise TimeoutError()
    async def lookup(key):
        return saved.get(key, {'status':'absent'})
    async def read(key):
        return {'x':1}
    scope = dict(tenant_id='t',event_id='e',business_version='b',module='m',stage='s',unit_key='u')
    async def invoke(data, resume=False):
        return await verified_write(scope,data,lookup,submit,read,resume=resume)
    with pytest.raises(ValueError):
        await invoke({'x':1},True)
    assert not sent
    assert (await invoke({'x':1}))['verified']
    assert (await invoke({'x':1},True))['verified']
    with pytest.raises(ValueError):
        await invoke({'x':2})
    assert len(sent)==1
