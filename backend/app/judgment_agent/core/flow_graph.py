from collections import defaultdict, deque
from collections.abc import Iterable

NODE_TYPES = frozenset({"AGENT", "FUNCTION", "HUMAN"})
JOIN_TYPES = frozenset({"all", "any"})


class FlowGraphError(ValueError):
    pass


def validate_flow_graph(
    graph: dict,
    *,
    known_agents: Iterable[str],
    known_functions: Iterable[str],
    known_conditions: Iterable[str],
) -> None:
    agents, functions, conditions = set(known_agents), set(known_functions), set(known_conditions)
    issues: list[str] = []
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    edges = graph.get("edges") if isinstance(graph, dict) else None
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise FlowGraphError("图必须包含 nodes 与 edges 列表")

    by_id: dict[str, dict] = {}
    for node in nodes:
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id or node_id in by_id:
            issues.append(f"节点 id 非法或重复: {node_id!r}")
            continue
        by_id[node_id] = node
        ntype = node.get("type")
        if ntype not in NODE_TYPES:
            issues.append(f"{node_id}: 未知节点类型 {ntype!r}")
        elif ntype == "AGENT":
            if node.get("fan_out") != "units" and node.get("agent") not in agents:
                issues.append(f"{node_id}: 未知 agent {node.get('agent')!r}")
            if node.get("fan_out") not in (None, "units"):
                issues.append(f"{node_id}: 不支持的 fan_out {node.get('fan_out')!r}")
        elif ntype == "FUNCTION" and node.get("function") not in functions:
            issues.append(f"{node_id}: 未知 function {node.get('function')!r}")
        if node.get("join") not in (None, *JOIN_TYPES):
            issues.append(f"{node_id}: 不支持的 join {node.get('join')!r}")

    entry = graph.get("entry")
    if entry not in by_id:
        issues.append(f"入口不存在: {entry!r}")

    incoming: dict[str, set[str]] = defaultdict(set)
    outgoing: dict[str, set[str]] = defaultdict(set)
    seen: set[tuple[str, str]] = set()
    for edge in edges:
        src, dst = edge.get("from"), edge.get("to")
        if src not in by_id or dst not in by_id:
            issues.append(f"边引用不存在: {src!r}->{dst!r}")
            continue
        if (src, dst) in seen:
            issues.append(f"重复边: {src}->{dst}")
        seen.add((src, dst))
        incoming[dst].add(src)
        outgoing[src].add(dst)
        cond = edge.get("condition")
        if cond is not None and cond.get("name") not in conditions:
            issues.append(f"{src}->{dst}: 未知条件 {cond.get('name')!r}")

    for node_id, node in by_id.items():
        if len(incoming[node_id]) > 1 and node.get("join") is None:
            issues.append(f"{node_id}: 多入边必须声明 join=all 或 join=any")

    if entry in by_id:
        reachable = _bfs(entry, outgoing)
        for node_id in by_id:
            if node_id not in reachable:
                issues.append(f"{node_id}: 从入口不可达")
        terminals = {n for n in by_id if not outgoing[n]}
        can_finish = _bfs(terminals, _reverse(outgoing))
        for node_id in by_id:
            if node_id not in can_finish:
                issues.append(f"{node_id}: 无法到达终点")
        if _has_cycle(by_id, outgoing):
            issues.append("流程存在环")

    if issues:
        raise FlowGraphError("; ".join(issues))


def condition_targets(graph: dict) -> dict[str, dict]:
    return {(edge["from"], edge["to"]): (edge.get("condition") or {}) for edge in graph.get("edges", [])}


def _reverse(outgoing: dict[str, set[str]]) -> dict[str, set[str]]:
    rev: dict[str, set[str]] = defaultdict(set)
    for src, dsts in outgoing.items():
        for dst in dsts:
            rev[dst].add(src)
    return rev


def _bfs(start: str | set[str], edges: dict[str, set[str]]) -> set[str]:
    starts = {start} if isinstance(start, str) else set(start)
    seen, queue = set(starts), deque(starts)
    while queue:
        current = queue.popleft()
        for nxt in edges.get(current, ()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def _has_cycle(nodes: dict[str, dict], outgoing: dict[str, set[str]]) -> bool:
    state: dict[str, int] = {}

    def dfs(n: str) -> bool:
        state[n] = 1
        for nxt in outgoing.get(n, ()):
            if state.get(nxt) == 1 or (state.get(nxt) is None and dfs(nxt)):
                return True
        state[n] = 2
        return False

    return any(state.get(n) is None and dfs(n) for n in nodes)
