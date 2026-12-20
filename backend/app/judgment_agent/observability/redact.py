from typing import Any

SENSITIVE_KEYS = frozenset({
    "authorization", "api_key", "apikey", "token", "secret", "password", "cookie", "set-cookie",
})


def redact(value: Any, max_str: int = 32) -> Any:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS or str(key).lower().endswith("token"):
                out[key] = "[REDACTED]"
            else:
                out[key] = redact(item, max_str)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(item, max_str) for item in value]
    if isinstance(value, str) and len(value) > max_str:
        return f"{value[:max_str]}…(len={len(value)})"
    return value
