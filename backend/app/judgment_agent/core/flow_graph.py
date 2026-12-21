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


_SLOTS = {'Step': (), 'Condition': ('steps', 'else_steps'), 'Router': ('choices',),
          'Steps': ('steps',), 'Parallel': ('steps',), 'Loop': ('steps',)}
_TARGETS = {'agent_id', 'executor_ref', 'team_id', 'workflow_id'}
_CALLBACK = {'Condition': 'evaluator', 'Router': 'selector', 'Loop': 'end_condition'}


def _native_config(code, kind, cfg, refs):
    if not isinstance(cfg, dict):
        raise FlowGraphError(f'{code}.config')
    allowed = {'description'}
    if 'description' in cfg and not isinstance(cfg['description'], str):
        raise FlowGraphError(f'{code}.description')
    if kind == 'Step':
        bindings = _TARGETS.intersection(cfg)
        if len(bindings) != 1:
            raise FlowGraphError(f'{code}.config 需要唯一执行对象')
        allowed.update(bindings)
    else:
        bindings = {_CALLBACK[kind]} if kind in _CALLBACK else set()
        allowed.update(bindings)
    if kind == 'Loop':
        allowed.add('max_iterations')
        limit = cfg.get('max_iterations')
        if type(limit) is not int or limit <= 0:
            raise FlowGraphError(f'{code}.max_iterations')
    for field in bindings:
        value = cfg.get(field)
        if not isinstance(value, str) or not value.strip() or value not in refs.get(field, ()):
            raise FlowGraphError(f'{code}.{field} 未注册')
    if extra := cfg.keys() - allowed:
        raise FlowGraphError(f'{code}.config 不支持 {sorted(extra)}')
    data = {'type': kind, 'name': code, **cfg}
    if kind == 'Step':
        data.update(step_id=code, max_retries=0)
    elif kind in _CALLBACK:
        data[_CALLBACK[kind] + '_type'] = 'function'
    return data


def native_tree(key, records, refs):
    """Reconstruct Agno configuration, never execute or schedule children here."""
    from copy import deepcopy

    nodes, contracts = {}, {}
    groups = defaultdict(dict)
    for row in records:
        code, kind = row.get('node_code'), row.get('node_type')
        if not isinstance(code, str) or not code.strip() or code in nodes:
            raise FlowGraphError(f'{code}.node_code')
        for field, expected in key.items():
            if row.get(field, expected) != expected:
                raise FlowGraphError(f'{code}.{field}')
        if row.get('handler_key') is not None or row.get('format_version', 2) != 2:
            raise FlowGraphError(f'{code}.handler_key/format_version')
        if not isinstance(kind, str) or kind not in _SLOTS:
            raise FlowGraphError(f'{code}.node_type')
        parent, slot, pos = row.get('parent_code'), row.get('slot'), row.get('position')
        if parent is not None and not isinstance(parent, str):
            raise FlowGraphError(f'{code}.parent_code')
        if not isinstance(slot, str):
            raise FlowGraphError(f'{code}.slot')
        siblings = groups[parent, slot]
        if type(pos) is not int or pos <= 0 or pos in siblings:
            raise FlowGraphError(f'{code}.position')
        contract = row.get('contract')
        if contract is not None and not isinstance(contract, dict):
            raise FlowGraphError(f'{code}.contract')
        contracts[code] = deepcopy(contract or {})
        nodes[code] = _native_config(code, kind, row.get('config'), refs)
        siblings[pos] = code
    roots = []
    for (parent, slot), siblings in groups.items():
        if parent is not None and parent not in nodes:
            raise FlowGraphError(f'{parent}.parent_code 不存在')
        slots = ('steps',) if parent is None else _SLOTS[nodes[parent]['type']]
        if slot not in slots:
            raise FlowGraphError(f'{parent}.slot {slot}')
        children = [nodes[siblings[p]] for p in sorted(siblings)]
        if parent is None:
            roots = children
        else:
            nodes[parent][slot] = children
    if not roots:
        raise FlowGraphError('缺少根步骤')
    pending, visited = list(roots), set()
    while pending:
        item = pending.pop()
        visited.add(item['name'])
        slots = _SLOTS[item['type']]
        if slots and not item.get(slots[0]):
            raise FlowGraphError(f"{item['name']}.{slots[0]} 不能为空")
        for slot in slots:
            pending.extend(item.get(slot, ()))
    if visited != nodes.keys():
        raise FlowGraphError(f'parent_code 孤环: {sorted(nodes.keys() - visited)}')
    return {'steps': roots, 'contracts': contracts}
