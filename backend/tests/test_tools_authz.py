import pytest
from judgment_agent.core.seed_data import MCP_WHITELIST_23, TOOL_NAMES_25
from judgment_agent.tools.authz import PermissionDenied, intersect_tools, require_tool_allowed


def test_intersection_reports_missing_and_unauthorized_separately():
    result = intersect_tools(
        discovered=set(TOOL_NAMES_25), whitelist=set(MCP_WHITELIST_23),
        agent_scope=set(MCP_WHITELIST_23), tenant_grant=set(MCP_WHITELIST_23),
        user_grant={"price_quote", "futures_main_contract", "futures_quote"},
    )
    assert result.unauthorized_discovered == frozenset({"market_order_execute", "raw_sql_query"})
    assert result.missing_in_service == frozenset()
    assert result.allowed == frozenset({"price_quote", "futures_main_contract", "futures_quote"})


def test_missing_in_service_reported():
    result = intersect_tools(
        discovered={"price_quote"}, whitelist={"price_quote", "inventory_query"},
        agent_scope={"price_quote", "inventory_query"},
        tenant_grant={"price_quote", "inventory_query"},
        user_grant={"price_quote", "inventory_query"},
    )
    assert result.missing_in_service == frozenset({"inventory_query"})
    assert result.allowed == frozenset({"price_quote"})


def test_call_time_recheck_denies_revoked_tool():
    require_tool_allowed("inventory_query", {"inventory_query"})
    with pytest.raises(PermissionDenied):
        require_tool_allowed("inventory_query", set())
