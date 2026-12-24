-- Caller owns the transaction. Back up and verify the shared schema and all writers first.
DO $$ BEGIN
 IF current_setting('transaction_isolation') <> 'repeatable read' OR NOT coalesce(
   (current_database()='judgment' AND current_user='deerflow' AND current_setting('judgment.stage',true)='agent-identity-migrate')
   OR (current_database()='judgment_test' AND current_user='judgment_test' AND current_setting('judgment.test_scope',true)='isolated' AND inet_server_addr()='127.0.0.1'::inet)
   OR (current_database()='template1' AND current_user='postgres' AND inet_server_addr() IS NULL AND version() LIKE '%compiled by emcc (Emscripten%' AND current_setting('judgment.stage',true)='agent-identity-rehearsal'),false)
 THEN RAISE EXCEPTION 'wrong target or guard'; END IF;
END $$;
SET LOCAL lock_timeout='2s';
LOCK TABLE public.agent IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid='public.agent'::regclass AND attname='agent_type' AND NOT attisdropped) THEN
   ALTER TABLE public.agent ADD COLUMN agent_type text;
   UPDATE public.agent SET agent_type='ANALYST';
 ELSIF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='public.agent'::regclass AND conname='agent_identity_check') THEN
   RAISE EXCEPTION 'unexpected partial identity migration';
 END IF;
END $$;
ALTER TABLE public.agent ALTER COLUMN agent_type SET NOT NULL, ALTER COLUMN agent_type DROP DEFAULT,
 ALTER COLUMN category_id DROP NOT NULL, ALTER COLUMN analyst_type DROP NOT NULL,
 DROP CONSTRAINT IF EXISTS agent_identity_check;
ALTER TABLE public.agent ADD CONSTRAINT agent_identity_check CHECK (
 (agent_type='GENERAL' AND analyst_type IS NULL AND (category_id IS NULL OR btrim(category_id)<>'')) OR
 (agent_type='ANALYST' AND category_id IS NOT NULL AND btrim(category_id)<>'' AND analyst_type IS NOT NULL AND analyst_type IN ('市场','政策','数据','技术'))
);
