-- Shared DDL. Development staging needs an explicit transaction-local guard.
DO $$ BEGIN
 IF current_database()='judgment' AND current_user='deerflow'
    AND current_setting('judgment.stage',true)='public-v14-create-only'
    AND current_setting('transaction_isolation')='repeatable read' THEN
    PERFORM pg_advisory_xact_lock(hashtext('judgment.public.v14'));
 ELSIF current_database() <> 'judgment_test' OR current_user <> 'judgment_test'
    OR current_setting('judgment.test_scope', true) IS DISTINCT FROM 'isolated'
    OR inet_server_addr() IS DISTINCT FROM '127.0.0.1'::inet THEN
    RAISE EXCEPTION 'isolated test database required';
 END IF;
END $$;
CREATE TABLE public.model_credential (
 tenant_id text, id text, name text NOT NULL, provider text NOT NULL, api_base text NOT NULL,
 api_format text NOT NULL, api_key_encrypted bytea NOT NULL CHECK(octet_length(api_key_encrypted)>0),
 scope text NOT NULL, owner_id text, revision int NOT NULL DEFAULT 1 CHECK(revision>0),
 created_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(), remark text, PRIMARY KEY(tenant_id,id),
 CHECK((scope='SYSTEM' AND owner_id IS NULL) OR (scope='PERSONAL' AND owner_id IS NOT NULL AND btrim(owner_id)<>''))
);
CREATE TABLE public.model (
 tenant_id text, id text, credential_id text NOT NULL, model_id text NOT NULL, name text NOT NULL,
 alias text CHECK(btrim(alias)<>''), show_alias boolean NOT NULL DEFAULT false,
 params jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(params)='object'), enabled boolean NOT NULL DEFAULT false,
 connection_status text NOT NULL DEFAULT 'UNTESTED' CHECK(connection_status IN ('UNTESTED','PASS','FAIL')),
 last_test_at timestamptz, revision int NOT NULL DEFAULT 1 CHECK(revision>0), remark text,
 PRIMARY KEY(tenant_id,id), UNIQUE(tenant_id,credential_id,model_id),
 FOREIGN KEY(tenant_id,credential_id) REFERENCES public.model_credential ON DELETE RESTRICT,
 CHECK(NOT show_alias OR alias IS NOT NULL), CHECK((connection_status='UNTESTED')=(last_test_at IS NULL))
);
CREATE TABLE public.agent (
 tenant_id text, id text, name text NOT NULL, category_id text,
 analyst_type text, agent_type text NOT NULL,
 CONSTRAINT agent_identity_check CHECK (
  (agent_type='GENERAL' AND analyst_type IS NULL AND (category_id IS NULL OR btrim(category_id)<>'')) OR
  (agent_type='ANALYST' AND category_id IS NOT NULL AND btrim(category_id)<>'' AND analyst_type IS NOT NULL AND analyst_type IN ('市场','政策','数据','技术'))
 ),
 enabled boolean NOT NULL DEFAULT false, remark text, PRIMARY KEY(tenant_id,id),
 UNIQUE(tenant_id,category_id,analyst_type)
);
CREATE TABLE public.agent_version (
 tenant_id text, agent_id text, version int CHECK(version>0), persona text, work_method text,
 model_ref text, resources jsonb NOT NULL DEFAULT '[]' CHECK(jsonb_typeof(resources)='array'),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','PUBLISHED','RETIRED')), remark text,
 PRIMARY KEY(tenant_id,agent_id,version), FOREIGN KEY(tenant_id,agent_id) REFERENCES public.agent ON DELETE RESTRICT,
 FOREIGN KEY(tenant_id,model_ref) REFERENCES public.model ON DELETE RESTRICT,
 CHECK(status='DRAFT' OR (persona IS NOT NULL AND work_method IS NOT NULL AND model_ref IS NOT NULL))
);
CREATE UNIQUE INDEX uq_agent_current ON public.agent_version(tenant_id,agent_id) WHERE status='PUBLISHED';
CREATE TABLE public.capability (
 tenant_id text, id text, name text NOT NULL, kind text NOT NULL CHECK(kind IN ('PROMPT','SKILL','PLUGIN','TEMPLATE')),
 module text NOT NULL, resource_type text NOT NULL, category_id text, enabled boolean NOT NULL DEFAULT false,
 remark text, PRIMARY KEY(tenant_id,id)
);
CREATE INDEX ix_cap_lookup ON public.capability(tenant_id,module,kind,resource_type,category_id,enabled);
CREATE TABLE public.capability_version (
 tenant_id text, capability_id text, version int CHECK(version>0), config jsonb NOT NULL CHECK(jsonb_typeof(config)='object'),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','PUBLISHED','RETIRED')), remark text,
 PRIMARY KEY(tenant_id,capability_id,version), FOREIGN KEY(tenant_id,capability_id) REFERENCES public.capability ON DELETE RESTRICT
);
CREATE UNIQUE INDEX uq_cap_current ON public.capability_version(tenant_id,capability_id) WHERE status='PUBLISHED';
CREATE TABLE public.orchestration (
 tenant_id text, flow_code text, version int CHECK(version>0), flow_name text NOT NULL,
 options jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(options)='object' AND NOT (options ? 'steps')),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','PUBLISHED','RETIRED')),
 sha256 char(64), created_at timestamptz NOT NULL DEFAULT now(), published_at timestamptz, remark text,
 PRIMARY KEY(tenant_id,flow_code,version), CHECK(status='DRAFT' OR (sha256 IS NOT NULL AND published_at IS NOT NULL))
);
CREATE UNIQUE INDEX uq_flow_current ON public.orchestration(tenant_id,flow_code) WHERE status='PUBLISHED';
CREATE TABLE public.orchestration_node (
 tenant_id text, flow_code text, version int, node_code text, node_name text NOT NULL,
 node_type text NOT NULL CHECK(node_type IN ('Step','Steps','Condition','Router','Parallel','Loop')),
 parent_code text, slot text NOT NULL DEFAULT 'steps', position int NOT NULL CHECK(position>0),
 config jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(config)='object'),
 contract jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(contract)='object'), remark text,
 PRIMARY KEY(tenant_id,flow_code,version,node_code),
 FOREIGN KEY(tenant_id,flow_code,version) REFERENCES public.orchestration ON DELETE RESTRICT,
 FOREIGN KEY(tenant_id,flow_code,version,parent_code) REFERENCES public.orchestration_node ON DELETE RESTRICT,
 CHECK((parent_code IS NULL AND slot='steps') OR (parent_code IS NOT NULL AND parent_code<>node_code AND slot IN ('steps','else_steps','choices')))
);
CREATE UNIQUE INDEX uq_node_root ON public.orchestration_node(tenant_id,flow_code,version,slot,position) WHERE parent_code IS NULL;
CREATE UNIQUE INDEX uq_node_child ON public.orchestration_node(tenant_id,flow_code,version,parent_code,slot,position) WHERE parent_code IS NOT NULL;

-- Copy only native V3 drafts for structural validation. No publish or reinterpretation of legacy bindings.
INSERT INTO public.orchestration(tenant_id,flow_code,version,flow_name,options,created_at,remark)
SELECT tenant_id,flow_code,version,flow_name,options,created_at,remark
FROM phase2.orchestration WHERE version=3 AND format_version=2 AND lower(status)='draft';
INSERT INTO public.orchestration_node(tenant_id,flow_code,version,node_code,node_name,node_type,
 parent_code,slot,position,config,contract,remark)
SELECT n.tenant_id,n.flow_code,n.version,n.node_code,n.node_name,n.node_type,n.parent_code,n.slot,
 n.position,n.config,coalesce(n.contract,'{}'::jsonb),n.remark
FROM phase2.orchestration_node n JOIN public.orchestration f USING(tenant_id,flow_code,version);
