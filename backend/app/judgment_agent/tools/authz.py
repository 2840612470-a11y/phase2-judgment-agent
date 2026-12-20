from collections.abc import Iterable
from dataclasses import dataclass


class PermissionDenied(PermissionError):
    pass


@dataclass(frozen=True)
class AuthzResult:
    allowed: frozenset[str]
    missing_in_service: frozenset[str]
    unauthorized_discovered: frozenset[str]


def intersect_tools(
    *,
    discovered: Iterable[str],
    whitelist: Iterable[str],
    agent_scope: Iterable[str],
    tenant_grant: Iterable[str],
    user_grant: Iterable[str],
) -> AuthzResult:
    d, w, a, t, u = (set(x) for x in (discovered, whitelist, agent_scope, tenant_grant, user_grant))
    return AuthzResult(
        allowed=frozenset(d & w & a & t & u),
        missing_in_service=frozenset(w - d),
        unauthorized_discovered=frozenset(d - w),
    )


def require_tool_allowed(tool_name: str, current_grants: Iterable[str]) -> None:
    if not tool_name or tool_name not in set(current_grants):
        raise PermissionDenied(f"工具未授权: {tool_name}")
