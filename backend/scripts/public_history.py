"""Backfill immutable evidence only for verified historical demo sessions."""
import sys
from pathlib import Path

from migrate_judgment_public import connect
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from judgment_agent.core.snapshot import snapshot_digest


def migrate():
    with connect(write=True) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        rows = c.execute("""SELECT f.run_id,f.snapshot,f.snapshot_sha256,f.state->'trace',
            f.created_at,s.session_id,s.session_data->'pilot_history'
            FROM phase2.flow_run f JOIN public.agno_jobs j ON j.id=f.run_id
            JOIN public.agno_runs r ON r.run_id=f.run_id AND r.session_id=j.session_id
            JOIN public.agno_sessions s ON s.session_id=r.session_id
            JOIN public.judgment_wide w ON w.tenant_id=f.tenant_id AND w.event_id=f.event_id
             AND w.business_version=f.snapshot->'event'->>'version' AND w.history ? f.run_id
            WHERE f.tenant_id='demo' AND f.user_id='ops' AND r.user_id='ops' AND s.user_id='ops'
            AND j.user_id='ops' AND f.flow_code='corn-judgment' AND f.flow_version=3
            AND f.mode='native-pilot' AND f.event_id='EVT-CORN-001' AND j.status='completed'
            AND f.status='verified' FOR UPDATE OF s""").fetchall()
        if len(rows) != 3 or len({r[5] for r in rows}) != 3:
            raise ValueError('unexpected session mapping')
        for rid, snap, digest, trace, created, sid, prior in rows:
            if snapshot_digest(snap) != digest or sid != 'pilot-' + rid:
                raise ValueError('snapshot mismatch')
            for agent in snap['definition']['agents'].values():
                agent['model'].pop('credential_ref', None)
                agent['model'].pop('base_url_env', None)
            doc = {'run_id': rid, 'tenant_id': 'demo', 'snapshot': snap, 'source_digest': digest,
                   'created_at': created.isoformat(), 'trace': trace}
            doc['digest'] = snapshot_digest(doc)
            if prior is not None:
                if prior != doc:
                    raise ValueError('conflicting history')
                continue
            result = c.execute("""UPDATE public.agno_sessions SET session_data=jsonb_set(
                  session_data,'{pilot_history}',%s) WHERE session_id=%s AND user_id='ops'
                  AND NOT session_data ? 'pilot_history' RETURNING session_data->'pilot_history'""",
                               (Jsonb(doc), sid)).fetchone()
            if not result or result[0] != doc:
                raise ValueError('history write failed')
        print('verified historical sessions:', len(rows))


if __name__ == '__main__':
    migrate()
