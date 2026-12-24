"""Resolve result names exclusively from frozen node contracts."""
import re
from collections import defaultdict
from graphlib import TopologicalSorter


_NAME = re.compile(r'[A-Za-z_][A-Za-z_0-9]{0,63}')


def verify(contracts, *, exclusive=()):
    if not isinstance(contracts, dict) or not contracts or 'request' in contracts:
        raise ValueError('缺少契约或节点名称冲突')
    producers = defaultdict(set)
    producers['request'].add('request')
    for code, row in contracts.items():
        if not isinstance(row, dict) or not isinstance(row.get('inputs'), list):
            raise ValueError(f'{code}：缺少输入契约')
        if 'output' in row:
            name = row['output']
            if not isinstance(name, str) or not _NAME.fullmatch(name) or name == 'request':
                raise ValueError(f'{code}：输出名无效')
            producers[name].add(code)
    for name, nodes in producers.items():
        if len(nodes) > 1 and not any(nodes <= group for group in exclusive):
            raise ValueError(f'{name}：多个非互斥来源')
    graph = TopologicalSorter()
    for code, row in contracts.items():
        seen, sources = set(), []
        for ref in row['inputs']:
            if not isinstance(ref, str):
                raise ValueError(f'{code}：输入格式无效')
            name = ref.removesuffix('?')
            if name not in producers or name in seen:
                raise ValueError(f'{code}：未知或重复输入 {name}')
            seen.add(name)
            graph.add(code, *producers[name])
            if name != 'request':
                sources.extend(sorted(producers[name]))
        if 'sources' in row and row['sources'] != sources:
            raise ValueError(f'{code}：显式来源不符')
    graph.prepare()


def validate_tree(rows):
    """Validate possible and guaranteed inputs in native execution order, independent of row order."""
    nodes, groups = {}, defaultdict(dict)
    for row in rows:
        code, pos = row['node_code'], row['position']
        group = groups[row['parent_code'], row['slot']]
        if not code or code in nodes or type(pos) is not int or pos < 1 or pos in group:
            raise ValueError('节点标识或排序无效')
        nodes[code] = row
        group[pos] = code
    contracts = {k:n['contract'] for k,n in nodes.items()}
    # Duplicates are checked below at their actual sequence/parallel join, not by ancestry alone.
    verify(contracts, exclusive=[set(nodes)])
    visited = set()

    def children(parent, slot='steps'):
        return [k for _, k in sorted(groups.get((parent, slot), {}).items())]

    def sequence(keys, possible, guaranteed):
        for key in keys:
            possible, guaranteed = visit(key, possible, guaranteed)
        return possible, guaranteed

    def visit(key, possible, guaranteed):
        visited.add(key)
        row, port = nodes[key], contracts[key]
        kind = row['node_type']
        if kind not in ('Step', 'Steps', 'Parallel', 'Router', 'Condition'):
            raise ValueError(f'{key}：不支持的节点类型')
        for ref in port['inputs']:
            if ref.removesuffix('?') not in (possible if ref.endswith('?') else guaranteed):
                raise ValueError(f'{key}：无法在执行前获得 {ref}')
        if kind in ('Steps', 'Parallel') and (port['inputs'] or 'output' in port):
            raise ValueError(f'{key}：容器不产生或消费数据')
        if 'output' in port:
            name = port['output']
            if name in possible:
                raise ValueError(f'{key}：结果存在非互斥来源')
            possible, guaranteed = possible | {name}, guaranteed | {name}
        if kind == 'Step':
            if 'output' not in port:
                raise ValueError(f'{key}：缺少结果名')
            return possible, guaranteed
        keys = children(key, 'choices' if kind == 'Router' else 'steps')
        if not keys:
            raise ValueError(f'{key}：空容器或缺少分支')
        if kind == 'Steps':
            return sequence(keys, possible, guaranteed)
        if kind == 'Condition':
            branches = [sequence(path, possible, guaranteed) for path in (keys, children(key, 'else_steps'))]
        else:
            branches = [visit(k, possible, guaranteed) for k in keys]
        if kind == 'Parallel':
            added = set()
            for outputs, required in branches:
                if added & outputs:
                    raise ValueError(f'{key}：并行结果重复')
                added.update(outputs - possible)
                guaranteed = guaranteed | required
            return possible | added, guaranteed
        if kind == 'Router':
            branches = [branch for child, branch in zip(keys, branches)
                        if nodes[child]['config'].get('stop') is not True]
            if not branches:
                raise ValueError('路由缺少可继续分支')
        return set.union(*(p for p, _ in branches)), set.intersection(*(g for _, g in branches))

    sequence(children(None), {'request'}, {'request'})
    if visited != set(nodes):
        raise ValueError('节点不可达或槽位不符')
    return nodes, contracts, groups


def resolve(contracts, code, values):
    data, links = {}, []
    for ref in contracts[code]['inputs']:
        name = ref.removesuffix('?')
        candidates = ['request'] if name == 'request' else [
            k for k, row in contracts.items() if row.get('output') == name]
        active = [k for k in candidates if k in values]
        if not candidates or len(active) > 1 or (not active and not ref.endswith('?')):
            raise ValueError(f'{code}：缺少或无法唯一定位上游结果 {name}')
        source = active[0] if active else candidates[0] if len(candidates) == 1 else None
        if active:
            data[name] = values[source]
        links.append(dict(来源节点=source, 结果名=name, 已接收=bool(active), 内容=values.get(source)))
    return data, links


def deliveries(steps):
    """仅反查实际接收记录，不把配置连线当作已交付。"""
    by_code = {row['节点']: row for row in steps.values() if '节点' in row}
    for row in by_code.values():
        row['下游'] = []
    for code, row in by_code.items():
        for link in row.get('上游', []):
            source = by_code.get(link['来源节点'])
            if source and link['已接收']:
                source['下游'].append(dict(接收节点=code, 结果名=link['结果名'], 内容=link['内容']))


def action(record, title, **details):
    record.setdefault('动作', []).append(dict(动作=title, **details))
