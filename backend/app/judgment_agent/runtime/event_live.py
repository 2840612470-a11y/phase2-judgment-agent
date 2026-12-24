"""Durable budget for the local Agno queue."""
from contextlib import contextmanager
from psycopg.types.json import Jsonb
from judgment_agent.core.snapshot import snapshot_digest
from judgment_agent.core.execution_policy import ExecutionPolicy

DEPLOY = 'demo-event-parallel'


def checked_contracts(rows, version):
    """Only for isolated free preview; never for queue submission."""
    from judgment_agent.workflows.event_contract import verify
    from judgment_agent.workflows.event_parallel import preview_contracts
    contracts = {n['node_code']: n['contract'] for n in rows}
    if len(contracts) != len(rows) or contracts.keys() != preview_contracts().keys():
        raise ValueError('流程与免费预演样例不匹配')
    if version == 2 and not any(contracts.values()):
        return None
    verify(contracts)
    return contracts


class Ledger:
    def __init__(self, connect, rid):
        self.connect, self.rid = connect, rid
        self.sid = 'budget-' + rid

    def create(self, snap):
        state = dict(snapshot=snap, digest=snapshot_digest(snap), calls={}, tools={}, steps={}, http=list(snap.get('http', [])))
        with self.connect(write=True) as c:
            inserted = c.execute("""INSERT INTO public.agno_sessions(session_id,session_type,workflow_id,user_id,session_data,created_at,updated_at)
                VALUES (%s,'workflow',%s,'ops',%s,extract(epoch from now())::bigint,extract(epoch from now())::bigint)
                ON CONFLICT DO NOTHING""", (self.sid,self.rid,Jsonb({'event_budget':state})))
            return inserted.rowcount == 1

    @contextmanager
    def edit(self, write=True):
        with self.connect(write=write) as c:
            row = c.execute("""SELECT session_data->'event_budget' AS data FROM public.agno_sessions
                WHERE session_id=%s AND workflow_id=%s AND user_id='ops' AND session_type='workflow'""" +
                (' FOR UPDATE' if write else ''), (self.sid,self.rid)).fetchone()
            if not row or not row['data']:
                raise ValueError('预算快照缺失')
            state = row['data']
            if snapshot_digest(state['snapshot']) != state['digest']:
                raise ValueError('预算快照摘要不符')
            yield state
            if write:
                c.execute("""UPDATE public.agno_sessions SET session_data=jsonb_set(session_data,'{event_budget}',%s),
                    updated_at=extract(epoch from now())::bigint WHERE session_id=%s""", (Jsonb(state),self.sid))

    def get(self):
        with self.edit(False) as state:
            return state

    def reserve(self, stage, code, digest, policy: ExecutionPolicy, tool=False):
        with self.edit() as state:
            rows = state['tools' if tool else 'calls']
            group = rows.setdefault(stage, {})
            attempts = group.get(code, [])
            if attempts:
                last = attempts[-1]
                if last['digest'] != digest or last['status'] == 'pending':
                    raise ValueError('已有未决请求或输入变化，禁止重复发送')
                if last['status'] == 'ok':
                    return last
                if tool or len(attempts) > policy.max_retries:
                    raise ValueError('重试已耗尽')
            if not attempts and len(group) >= (policy.max_tool_calls if tool else policy.max_model_calls):
                raise ValueError('执行预算耗尽')
            if sum(len(v) for k in ('calls','tools') for v in state[k].get(stage, {}).values()) >= policy.max_steps:
                raise ValueError('阶段执行步数已耗尽')
            limit = min(15, state.get('model_limit',15), state.get('snapshot', {}).get('offer', {}).get('model_limit', 15))
            if not tool and sum(len(a) for g in rows.values() for a in g.values()) >= limit:
                raise ValueError('联调运行总上限已达到')
            group.setdefault(code, []).append(dict(status='pending',digest=digest,attempt=len(attempts)+1))

    def finish(self, stage, code, status, value=None, tool=False):
        with self.edit() as state:
            last = state['tools' if tool else 'calls'][stage][code][-1]
            if last['status'] != 'pending':
                raise ValueError('请求状态异常')
            last.update(status=status, value=value)
