-- Keep source rows unchanged. Development staging uses one consistent snapshot.
DO $$ BEGIN
 IF current_database()='judgment' AND current_user='deerflow'
    AND current_setting('judgment.stage',true)='public-v14-create-only'
    AND current_setting('transaction_isolation')='repeatable read' THEN
    PERFORM pg_advisory_xact_lock(hashtext('judgment.public.v14'));
    RETURN;
 ELSIF current_database() <> 'judgment_test' OR current_user <> 'judgment_test'
    OR current_setting('judgment.test_scope', true) IS DISTINCT FROM 'isolated'
    OR inet_server_addr() IS DISTINCT FROM '127.0.0.1'::inet THEN
    RAISE EXCEPTION 'isolated test database required';
 END IF;
 LOCK TABLE mock_business.event, mock_business.baseline, mock_business.task,
   mock_business.task_form, mock_business.write_receipt, mock_business.judgment_wide IN SHARE MODE NOWAIT;
END $$;
CREATE TABLE public.judgment_wide (
 tenant_id text, event_id text, business_version text, task_id text,
 event jsonb NOT NULL, snapshot jsonb NOT NULL, task jsonb NOT NULL,
 topics jsonb NOT NULL, analyst_plan jsonb NOT NULL, analyst_results jsonb NOT NULL,
 dispatch_log jsonb NOT NULL, evaluation jsonb NOT NULL, receipts jsonb NOT NULL,
 history jsonb NOT NULL, source_form jsonb,
 PRIMARY KEY(tenant_id,event_id,business_version), UNIQUE(tenant_id,task_id)
);
INSERT INTO public.judgment_wide
SELECT e.tenant_id,e.event_id,e.version,t.task_id,to_jsonb(e),coalesce(to_jsonb(b),'{}'),
 coalesce(to_jsonb(t),'{}'),coalesce(f.form->'topics','[]'),coalesce(f.form->'analyst_plan','{}'),
 coalesce(f.form->'analyst_results','{}'),coalesce(f.form->'dispatch_log','[]'),coalesce(f.form->'evaluation','[]'),
 coalesce((SELECT jsonb_object_agg(r.idempotency_key,to_jsonb(r)) FROM mock_business.write_receipt r
 WHERE r.tenant_id=e.tenant_id AND r.response->>'task_id'=t.task_id AND r.response->>'business_version'=e.version),'{}'),
 coalesce((SELECT jsonb_object_agg(w.run_id,to_jsonb(w)) FROM mock_business.judgment_wide w
 WHERE w.tenant_id=e.tenant_id AND w.event_id=e.event_id AND w.version=e.version),'{}'),f.form
FROM mock_business.event e
LEFT JOIN mock_business.baseline b ON (b.tenant_id,b.event_id,b.business_version)=(e.tenant_id,e.event_id,e.version)
LEFT JOIN mock_business.task t ON (t.tenant_id,t.event_id,t.business_version)=(e.tenant_id,e.event_id,e.version)
LEFT JOIN mock_business.task_form f ON (f.tenant_id,f.task_id,f.business_version)=(t.tenant_id,t.task_id,t.business_version);
DO $$ BEGIN
 IF (SELECT count(*) FROM mock_business.baseline) <> (SELECT count(*) FROM public.judgment_wide WHERE snapshot <> '{}')
 OR (SELECT count(*) FROM mock_business.task) <> (SELECT count(task_id) FROM public.judgment_wide)
 OR (SELECT count(*) FROM mock_business.task_form) <> (SELECT count(source_form) FROM public.judgment_wide)
 OR (SELECT count(*) FROM mock_business.judgment_wide) <> (SELECT count(*) FROM public.judgment_wide, LATERAL jsonb_object_keys(history))
 OR (SELECT count(*) FROM mock_business.write_receipt) <> (SELECT count(*) FROM public.judgment_wide, LATERAL jsonb_object_keys(receipts))
 OR EXISTS (SELECT 1 FROM public.judgment_wide w, LATERAL jsonb_each(w.receipts) r
   WHERE r.key IS DISTINCT FROM r.value->'response'->>'receipt_id'
      OR r.value->'response'->>'unit_key' IS NULL OR r.value->'response'->'fields' IS NULL
      OR w.analyst_results->(r.value->'response'->>'unit_key') IS DISTINCT FROM r.value->'response'->'fields')
 THEN RAISE EXCEPTION 'unmatched business records'; END IF;
END $$;
