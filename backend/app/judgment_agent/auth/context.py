import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    tenant_id: str
    user_id: str
    role: str  # operator | viewer


LOCAL_USERS = {
    "ops": {"tenant_id": "demo", "user_id": "ops", "role": "operator"},
    "viewer": {"tenant_id": "demo", "user_id": "viewer", "role": "viewer"},
    "other": {"tenant_id": "other", "user_id": "other", "role": "operator"},
}


def resolve_actor(user: str | None, token: str | None) -> Actor:
    if not token or token != os.environ.get("DEMO_API_TOKEN") or not user:
        raise PermissionError("本地演示令牌无效")
    record = LOCAL_USERS.get(user)
    if record is None:
        raise PermissionError("未知演示用户")
    return Actor(**record)
