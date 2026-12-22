DO $$ BEGIN
 IF current_database()<>'judgment' OR current_user<>'deerflow' OR current_setting('judgment.stage',true) IS DISTINCT FROM 'corn-v4-draft' THEN RAISE EXCEPTION 'wrong target'; END IF;
END $$;
INSERT INTO public.orchestration(tenant_id,flow_code,version,flow_name,remark)
VALUES ('demo','corn-judgment',4,'玉米事件研判 V1.4','已建档事件进入，定稿仅交接，不发布报告');
INSERT INTO public.orchestration_node(tenant_id,flow_code,version,node_code,node_name,node_type,parent_code,slot,position,config,contract,remark)
SELECT 'demo','corn-judgment',4,code,title,kind,parent,slot,pos,
 CASE WHEN src='native' THEN '{}'::jsonb WHEN src='review' THEN '{"human_review":{"requires_output_review":true,"on_reject":"cancel"}}'::jsonb
 ELSE jsonb_build_object('binding',jsonb_strip_nulls(jsonb_build_object('source',src,'module',module,'stage',stage))) END,
 jsonb_build_object('inputs',string_to_array(inputs,','),'output',outkey),inputs||' → '||title||' → '||outkey
FROM (VALUES
 ('prepare','并行准备','Parallel',NULL,'steps',1,'native',NULL,NULL,'event','evidence'),
 ('classify','事件判别','Step','prepare','steps',1,'module_rule','event','event_judge','event','classification'),
 ('graph_path','图谱定位与传导','Step','prepare','steps',2,'module_rule','event','graph_path','event','impact_path'),
 ('relevance','相关性判断','Condition',NULL,'steps',2,'function',NULL,'relevant','classification','relevant'),
 ('end_unrelated','不相关则终止','Step','relevance','else_steps',1,'function',NULL,'stop','classification','termination'),
 ('initial_judge','取数与走势初判','Step','relevance','steps',1,'module_rule','event','initial_judge','classification,impact_path','trend'),
 ('release_route','放行分流','Router','relevance','steps',2,'function',NULL,'release','trend','decision'),
 ('approve','自动通过','Step','release_route','choices',1,'function',NULL,'approve','trend','approval'),
 ('human_confirm','人工确认放行','Step','release_route','choices',2,'review',NULL,NULL,'trend','approval'),
 ('reject','不研判则终止','Step','release_route','choices',3,'function',NULL,'stop','trend','termination'),
 ('ensure_task','幂等创建任务','Step','relevance','steps',3,'function',NULL,'ensure_task','approval,event','task'),
 ('read_baseline','读取现状快照','Step','relevance','steps',4,'function',NULL,'read_baseline','task','snapshot'),
 ('split_topics','拆题与校验','Step','relevance','steps',5,'module_rule','task','split_topics','event,snapshot','topics'),
 ('candidates','读取候选人与共享数据项','Step','relevance','steps',6,'function',NULL,'candidates','topics,snapshot','candidates'),
 ('report','按人并行报到','Step','relevance','steps',7,'analyst','task','report','candidates,topics,event,snapshot','reports'),
 ('plan_assignment','校验认领并冻结计划','Step','relevance','steps',8,'function',NULL,'freeze_plan','reports,topics','analyst_plan'),
 ('analyst_units','按分析师与题目并行执行','Step','relevance','steps',9,'analyst','task','analysis','analyst_plan,snapshot','analyst_results'),
 ('join_units','汇合执行终态','Step','relevance','steps',10,'function',NULL,'join_units','analyst_results','coverage'),
 ('assemble_forms','汇合八组表单并独立回读','Step','relevance','steps',11,'function',NULL,'assemble_forms','coverage,task','form'),
 ('cross_review','第一轮出卡','Step','relevance','steps',12,'module_rule','cross','cross_review','form','card'),
 ('check_card','第二轮核对','Step','relevance','steps',13,'module_rule','cross','check_card','card,form','check_result'),
 ('revision_gate','是否需要改卡','Condition','relevance','steps',14,'function',NULL,'needs_revision','check_result','revise'),
 ('revise_card','第三轮改卡','Step','revision_gate','steps',1,'module_rule','cross','revise_card','card,check_result','revision'),
 ('validate_card','校验格式与引用','Step','relevance','steps',15,'function',NULL,'validate_card','card,check_result,revision?','final_card'),
 ('finalize_handoff','交接待出报告','Step','relevance','steps',16,'function',NULL,'handoff','final_card','handoff_status')
) n(code,title,kind,parent,slot,pos,src,module,stage,inputs,outkey);
INSERT INTO public.capability(tenant_id,id,name,kind,module,resource_type) VALUES
 ('demo','prompt.report','分析师报到','PROMPT','task','report'),('demo','prompt.analysis','按题研判','PROMPT','task','analysis'),('demo','prompt.revise_card','按意见改卡','PROMPT','cross','revise_card');
INSERT INTO public.capability_version(tenant_id,capability_id,version,config) VALUES
 ('demo','prompt.report',1,jsonb_build_object('instructions','按本人专长认领题目，claims 每项含 topic 题号和 data 数据项编号数组。仅用清单内数据项。不参与时 claims 为空且 reason 至少20字。')),
 ('demo','prompt.analysis',1,jsonb_build_object('instructions','只分析分配的一题，按现有证据对照现状，不虚构取数、换算或联网。输出 status、summary、references。无贡献时说明至少20字理由。')),
 ('demo','prompt.revise_card',1,jsonb_build_object('instructions','根据核对意见修改判断卡，保留原始引用，不增加无依据的事实。'));
