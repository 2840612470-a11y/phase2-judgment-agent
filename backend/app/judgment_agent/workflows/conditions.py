from collections.abc import Callable

CONDITIONS: dict[str, Callable[[dict, dict], bool]] = {
    "related": lambda out, params: bool(out.get("related")) is bool(params.get("value")),
    "confidence_gte": lambda out, params: (
        float(out.get("confidence", -1)) >= float(params.get("value", 0))),
    "confidence_lt": lambda out, params: (
        float(out.get("confidence", 101)) < float(params.get("value", 100))),
    "decision": lambda out, params: out.get("decision") == params.get("value"),
}


def evaluate_condition(condition: dict | None, output: dict) -> bool:
    if condition is None:
        return True
    name = condition.get("name")
    func = CONDITIONS.get(name)
    if func is None:
        raise ValueError(f"未注册条件: {name!r}")
    return bool(func(output, condition.get("params") or {}))
