import json
import os
from dataclasses import dataclass


class AuthError(PermissionError):
    pass


@dataclass(frozen=True)
class Actor:
    tenant_id: str
    user_id: str
    roles: frozenset[str]


def resolve_actor(authorization: str | None) -> Actor:
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError("缺少 Bearer 令牌")
    token = authorization.removeprefix("Bearer ").strip()
    tokens = json.loads(os.environ.get("DEMO_BUSINESS_TOKENS", "{}"))
    record = tokens.get(token)
    if record is None:
        raise AuthError("令牌无效")
    return Actor(tenant_id=record["tenant_id"], user_id=record["user_id"],
                 roles=frozenset(record.get("roles", [])))
