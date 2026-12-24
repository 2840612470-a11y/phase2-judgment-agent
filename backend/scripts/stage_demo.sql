DO $$ BEGIN
 IF NOT coalesce((current_database()='judgment_test' AND current_user='judgment_test'
  AND current_setting('judgment.test_scope',true)='isolated' AND inet_server_addr()='127.0.0.1'::inet)
 OR (current_database()='judgment' AND current_user='deerflow' AND current_setting('judgment.stage',true)='public-v14-create-only'
  AND current_setting('transaction_isolation')='repeatable read'), false) THEN RAISE EXCEPTION 'wrong target'; END IF;
END $$;
CREATE TABLE public.agno_sessions (LIKE phase2_native.agno_sessions INCLUDING ALL);
CREATE TABLE public.agno_runs (LIKE phase2_native.agno_runs INCLUDING ALL);
ALTER TABLE public.agno_runs ADD FOREIGN KEY(session_id) REFERENCES public.agno_sessions(session_id) ON DELETE CASCADE;
CREATE TABLE public.agno_jobs (LIKE phase2_native.pilot_jobs INCLUDING ALL);
CREATE TABLE public.agno_schema_versions (LIKE phase2_native.agno_schema_versions INCLUDING ALL);
INSERT INTO public.agno_sessions SELECT * FROM phase2_native.agno_sessions;
INSERT INTO public.agno_runs SELECT * FROM phase2_native.agno_runs;
INSERT INTO public.agno_jobs SELECT * FROM phase2_native.pilot_jobs;
INSERT INTO public.agno_schema_versions(table_name,version,created_at,updated_at)
 SELECT CASE WHEN table_name='pilot_jobs' THEN 'agno_jobs' ELSE table_name END,version,created_at,updated_at FROM phase2_native.agno_schema_versions;
INSERT INTO public.agent(tenant_id,id,name,category_id,analyst_type,agent_type,remark)
 SELECT 'demo',id,kind||'分析师','玉米',kind,'ANALYST','联调草稿，未绑定已验证模型' FROM (VALUES
 ('market_analyst','市场'),('policy_analyst','政策'),('data_analyst','数据'),('technical_analyst','技术')) a(id,kind);
INSERT INTO public.agent_version(tenant_id,agent_id,version,persona,work_method,remark)
 SELECT a.tenant_id,a.id,coalesce(v.version,1),coalesce(v.instructions,CASE WHEN a.analyst_type='政策' THEN '分析政策适用范围、生效时间与玉米供需传导。' ELSE '分析玉米生产技术、单产及替代路径的影响。' END),
 '按题取数、换算口径、对照现状、核查旁证并给出带引用的判断。','待核对资源与模型授权，禁止发布'
 FROM public.agent a LEFT JOIN phase2.agent_version v ON a.tenant_id=v.tenant_id AND a.id=v.agent_code AND v.version=2;
INSERT INTO public.capability(tenant_id,id,name,kind,module,resource_type,remark)
 SELECT tenant_id,code,code,'PLUGIN','demo',kind,remark FROM phase2.capability WHERE tenant_id='demo';
INSERT INTO public.capability_version(tenant_id,capability_id,version,config,remark)
 SELECT tenant_id,capability_code,version,config,remark FROM phase2.capability_version WHERE tenant_id='demo';
INSERT INTO public.capability(tenant_id,id,name,kind,module,resource_type)
 SELECT 'demo','prompt.'||role,title,'PROMPT',mod,stage FROM (VALUES
 ('classifier','事件判别','event','event_judge'),('graph_analyst','图谱分析','event','graph_path'),
 ('initial_judge','走势初判','event','initial_judge'),('topic_splitter','拆题','task','split_topics'),
 ('cross_analyst','交叉研判','cross','cross_review'),('card_checker','判断卡核对','cross','check_card')) p(role,title,mod,stage);
INSERT INTO public.capability_version(tenant_id,capability_id,version,config,remark)
 SELECT v.tenant_id,c.id,v.version,jsonb_build_object('instructions',v.instructions),'历史指令草稿，未启用'
 FROM phase2.agent_version v JOIN public.capability c ON c.tenant_id=v.tenant_id AND c.id='prompt.'||v.agent_code;
