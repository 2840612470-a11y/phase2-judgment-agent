from judgment_agent.workflows.conditions import CONDITIONS
from judgment_agent.workflows.rules import RULES

DEMO_TENANT = "demo"
FLOW_CODE = "corn-judgment"


def corn_draft_nodes():
    def step(code, name, role, position, parent, sources, schema=None):
        contract = {'sources': sources, 'allowed_fields': []}
        if schema:
            contract['output_schema'] = schema
        return {'node_code': code, 'node_name': name, 'node_type': 'Step',
                'position': position, 'parent_code': parent, 'slot': 'steps',
                'config': {'agent_id': role}, 'contract': contract,
                'remark': f"{name}：读取{'、'.join(sources)}，仅返回结果，不写业务库"}

    return [
        {'node_code': 'prepare', 'node_name': '并行准备', 'node_type': 'Parallel',
         'position': 1, 'parent_code': None, 'slot': 'steps', 'config': {}, 'contract': {},
         'remark': '按事件并行判别相关性与影响路径，汇合后交给初判'},
        step('classify', '事件相关性判别', 'classifier', 1, 'prepare', ['event'], 'classification'),
        step('graph_path', '影响路径分析', 'graph_analyst', 2, 'prepare', ['event']),
        step('initial_judge', '走势初判', 'initial_judge', 2, None,
             ['event', 'classify', 'graph_path'], 'initial_judge'),
    ]

CONDITION_NAMES = tuple(CONDITIONS)
RULE_NAMES = tuple(RULES)

TOOL_NAMES_25 = (
    "date_query", "price_quote", "futures_main_contract", "futures_quote", "spot_price",
    "inventory_query", "inventory_history", "port_arrival_query", "port_arrival_history",
    "shipment_query", "production_query", "consumption_query", "import_export_query",
    "policy_news_query", "weather_query", "freight_index_query", "basis_query", "spread_query",
    "warehouse_receipt_query", "crusher_operating_rate_query", "sector_flow_query",
    "positions_query", "calendar_query", "market_order_execute", "raw_sql_query",
)
MCP_WHITELIST_23 = TOOL_NAMES_25[:23]

SEED_MODELS = [
    {"tenant_id": "demo", "code": "offline-mock", "version": 1, "provider": "offline",
     "model_id": "offline-mock", "credential_ref": None, "base_url_env": None,
     "params": {}, "authorized": True, "status": "published"},
    {"tenant_id": "demo", "code": "deepseek-pro", "version": 1, "provider": "deepseek",
     "model_id": "deepseek-v4-pro-0813", "credential_ref": "env:DEEPSEEK_API_KEY",
     "base_url_env": "DEEPSEEK_BASE_URL", "params": {}, "authorized": False, "status": "published"},
]

SEED_AGENTS = [
    {"tenant_id": "demo", "agent_code": "classifier", "version": 1, "instructions":
     "按 judgment-demo Skill 判别事件是否相关并给出置信度，仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": ["judgment-demo"],
     "capabilities": ["calculator"], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "graph_analyst", "version": 1,
     "instructions": "输出影响路径（相关节点与边），仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": [],
     "capabilities": ["graph-http"], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "initial_judge", "version": 1,
     "instructions": "综合判别与影响路径给出走势初判与置信度，仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": [],
     "capabilities": [], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "topic_splitter", "version": 1,
     "instructions": "按底数拆题，题数不超过基线 split_limit，仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": [],
     "capabilities": [], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "market_analyst", "version": 1,
     "instructions": "按分配题号用价格工具分析，仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": [],
     "capabilities": ["data-search-mcp"], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "data_analyst", "version": 1,
     "instructions": "按 corn-analysis-demo Skill 查询 C51 并核对单位时点，仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": ["corn-analysis-demo"],
     "capabilities": ["indicator", "data-search-mcp"], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "cross_analyst", "version": 1,
     "instructions": "交叉研判八组表单并出卡，仅输出 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": [],
     "capabilities": [], "params": {}, "status": "published"},
    {"tenant_id": "demo", "agent_code": "card_checker", "version": 1,
     "instructions": "核对出卡结果，输出 decision=pass|revise 的 JSON。",
     "model_code": "offline-mock", "model_version": 1, "skills": [],
     "capabilities": [], "params": {}, "status": "published"},
]

SEED_CAPABILITIES = [
    {"tenant_id": "demo", "capability_code": "calculator", "version": 1, "status": "published",
     "config": {"include": ["divide", "multiply", "subtract"]}},
    {"tenant_id": "demo", "capability_code": "indicator", "version": 1, "status": "published",
     "config": {"fixtures": {"C51": {"value": 2380, "unit": "吨", "source": "SYNTHETIC"}}}},
    {"tenant_id": "demo", "capability_code": "graph-http", "version": 1, "status": "published",
     "config": {"transport": "synthetic"}},
    {"tenant_id": "demo", "capability_code": "data-search-mcp", "version": 1,
     "status": "published",
     "config": {"alias": "data-search-mcp", "transport": "streamable-http",
                "endpoint_env": "DATA_SEARCH_MCP_ENDPOINT",
                "credential_ref": "env:DATA_SEARCH_MCP_TOKEN",
                "timeout_seconds": 60, "whitelist": list(MCP_WHITELIST_23),
                "role_scopes": {
                    "market_analyst": ["price_quote", "futures_main_contract", "futures_quote"],
                    "data_analyst": ["inventory_query", "port_arrival_query", "inventory_history"],
                }}},
]


def build_flow_v1_graph() -> dict:
    return {
        "entry": "start",
        "nodes": [
            {"id": "start", "type": "FUNCTION", "function": "start"},
            {"id": "classify", "type": "AGENT", "agent": "classifier"},
            {"id": "graph_path", "type": "AGENT", "agent": "graph_analyst"},
            {"id": "initial_judge", "type": "AGENT", "agent": "initial_judge", "join": "all"},
            {"id": "release_gate", "type": "FUNCTION", "function": "release_decision",
             "params": {"threshold": 80}},
            {"id": "end_unrelated", "type": "FUNCTION", "function": "end_unrelated",
             "join": "any"},
            {"id": "human_confirm", "type": "HUMAN", "params": {"role": "reviewer"}},
            {"id": "ensure_task", "type": "FUNCTION", "function": "ensure_task", "join": "any"},
            {"id": "read_baseline", "type": "FUNCTION", "function": "read_baseline"},
            {"id": "split_topics", "type": "AGENT", "agent": "topic_splitter"},
            {"id": "collect_reports", "type": "HUMAN", "params": {"kind": "report"}},
            {"id": "plan_assignment", "type": "FUNCTION", "function": "build_assignment_plan"},
            {"id": "analyst_units", "type": "AGENT", "fan_out": "units", "join": "all"},
            {"id": "assemble_forms", "type": "FUNCTION", "function": "assemble_forms"},
            {"id": "cross_review", "type": "AGENT", "agent": "cross_analyst"},
            {"id": "check_card", "type": "AGENT", "agent": "card_checker"},
            {"id": "revise_card", "type": "AGENT", "agent": "cross_analyst"},
            {"id": "recheck_card", "type": "AGENT", "agent": "card_checker"},
            {"id": "finalize_handoff", "type": "FUNCTION", "function": "finalize_handoff",
             "join": "any"},
        ],
        "edges": [
            {"from": "start", "to": "classify"},
            {"from": "start", "to": "graph_path"},
            {"from": "classify", "to": "end_unrelated",
             "condition": {"name": "related", "params": {"value": False}}},
            {"from": "classify", "to": "initial_judge",
             "condition": {"name": "related", "params": {"value": True}}},
            {"from": "graph_path", "to": "initial_judge"},
            {"from": "initial_judge", "to": "release_gate"},
            {"from": "release_gate", "to": "ensure_task",
             "condition": {"name": "decision", "params": {"value": "approved"}}},
            {"from": "release_gate", "to": "human_confirm",
             "condition": {"name": "decision", "params": {"value": "needs_human"}}},
            {"from": "release_gate", "to": "end_unrelated",
             "condition": {"name": "decision", "params": {"value": "rejected"}}},
            {"from": "human_confirm", "to": "ensure_task",
             "condition": {"name": "decision", "params": {"value": "approved"}}},
            {"from": "ensure_task", "to": "read_baseline"},
            {"from": "read_baseline", "to": "split_topics"},
            {"from": "split_topics", "to": "collect_reports"},
            {"from": "collect_reports", "to": "plan_assignment"},
            {"from": "plan_assignment", "to": "analyst_units"},
            {"from": "analyst_units", "to": "assemble_forms"},
            {"from": "assemble_forms", "to": "cross_review"},
            {"from": "cross_review", "to": "check_card"},
            {"from": "check_card", "to": "finalize_handoff",
             "condition": {"name": "decision", "params": {"value": "pass"}}},
            {"from": "check_card", "to": "revise_card",
             "condition": {"name": "decision", "params": {"value": "revise"}}},
            {"from": "revise_card", "to": "recheck_card"},
            {"from": "recheck_card", "to": "finalize_handoff"},
        ],
    }
