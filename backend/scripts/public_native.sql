-- Only for the temporary local PostgreSQL rehearsal. Run inside one transaction.
DO $$ BEGIN
 IF current_database() <> 'judgment_test' OR current_user <> 'judgment_test'
    OR current_setting('judgment.test_scope', true) IS DISTINCT FROM 'isolated'
    OR inet_server_addr() IS DISTINCT FROM '127.0.0.1'::inet THEN
    RAISE EXCEPTION 'isolated test database required';
 END IF;
 LOCK TABLE phase2_native.pilot_jobs IN ACCESS EXCLUSIVE MODE NOWAIT;
 IF EXISTS (SELECT 1 FROM phase2_native.pilot_jobs WHERE status IS DISTINCT FROM 'completed') THEN
    RAISE EXCEPTION 'unresolved job';
 END IF;
 ALTER TABLE phase2_native.pilot_jobs RENAME TO agno_jobs;
 ALTER TABLE phase2_native.agno_jobs SET SCHEMA public;
 ALTER TABLE phase2_native.agno_sessions SET SCHEMA public;
 ALTER TABLE phase2_native.agno_runs SET SCHEMA public;
 ALTER TABLE phase2_native.agno_schema_versions SET SCHEMA public;
END $$;
