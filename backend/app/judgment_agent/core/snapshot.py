import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from judgment_agent.core.flow_graph import FlowGraphError, validate_flow_graph
from judgment_agent.core.seed_data import CONDITION_NAMES, RULE_NAMES
from judgment_agent.skills.resolver import package_digest
from judgment_agent.core.tables import (
    agent_version,
    capability,
    capability_version,
    model,
    orchestration,
    orchestration_node,
)


class ConfigError(ValueError):
    pass


def snapshot_digest(snapshot: dict) -> str:
    raw = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def agent_spec(snapshot: dict, agent_code: str) -> dict:
    spec = snapshot.get("agents", {}).get(agent_code)
    if spec is None:
        raise ConfigError(f"快照中无 Agent: {agent_code}")
    return spec


def _resolve_agents(session: Session, tenant_id: str) -> dict:
    rows = session.execute(
        select(agent_version).where(
            agent_version.c.tenant_id == tenant_id,
            agent_version.c.status == "published",
        ).order_by(agent_version.c.agent_code, agent_version.c.version)
    ).mappings().all()
    latest: dict[str, dict] = {}
    for row in rows:
        latest[row["agent_code"]] = dict(row)

    models = session.execute(
        select(model).where(model.c.tenant_id == tenant_id, model.c.status == "published")
    ).mappings().all()
    model_index = {(m["code"], m["version"]): dict(m) for m in models}

    caps = session.execute(
        select(capability_version).where(
            capability_version.c.tenant_id == tenant_id,
            capability_version.c.status == "published",
        ).order_by(capability_version.c.capability_code, capability_version.c.version)
    ).mappings().all()
    cap_index = {c["capability_code"]: dict(c) for c in caps}

    kinds = dict(session.execute(
        select(capability.c.code, capability.c.kind).where(capability.c.tenant_id == tenant_id)
    ).all())

    agents: dict[str, dict] = {}
    for code, row in latest.items():
        m = model_index.get((row["model_code"], row["model_version"]))
        if m is None:
            raise ConfigError(
                f"Agent {code} 引用的模型不存在: {row['model_code']} v{row['model_version']}")
        caps_resolved = []
        for item in row["capabilities"]:
            cap_code = item if isinstance(item, str) else item.get("code")
            cap = cap_index.get(cap_code)
            if cap is None:
                raise ConfigError(f"Agent {code} 引用的能力不存在: {item!r}")
            caps_resolved.append({
                "code": cap["capability_code"], "version": cap["version"],
                "kind": kinds.get(cap["capability_code"], "tool"), "config": cap["config"],
            })
        agents[code] = {
            "version": row["version"], "instructions": row["instructions"],
            "model": {k: m[k] for k in ("code", "version", "provider", "model_id",
                                        "credential_ref", "base_url_env", "params", "authorized")},
            "skills": list(row["skills"]), "capabilities": caps_resolved,
            "skill_digests": {key: package_digest(key) for key in row["skills"]},
        }
    return agents


def native_definition(key, records, refs, options):
    from judgment_agent.core.flow_graph import FlowGraphError, native_tree

    if set(key) != {'tenant_id', 'flow_code', 'version'} or type(key['version']) is not int or key['version'] < 1:
        raise FlowGraphError('流程版本非法')
    if not all(isinstance(key[k], str) and key[k].strip() for k in ('tenant_id', 'flow_code')):
        raise FlowGraphError('流程身份非法')
    if not isinstance(options, dict) or options.keys() - {'description'} or not isinstance(options.get('description', ''), str):
        raise FlowGraphError('options 参数非法')
    return {'key': dict(key), 'options': dict(options), **native_tree(key, records, refs)}


def load_native(session, key, refs):
    from judgment_agent.core.flow_graph import FlowGraphError

    if set(key) != {'tenant_id', 'flow_code', 'version'}:
        raise FlowGraphError('流程身份缺失')
    header = session.execute(select(orchestration).filter_by(**key, format_version=2, status='published')).mappings().one_or_none()
    if header is None:
        raise FlowGraphError('原生流程版本不存在')
    rows = session.execute(select(orchestration_node).filter_by(**key)).mappings()
    frozen = native_definition(key, rows, refs, header['options'])
    if snapshot_digest(frozen) != header['sha256']:
        raise FlowGraphError('原生编排摘要不符')
    return frozen


def build_snapshot(session: Session, *, tenant_id: str, flow_code: str,
                   flow_version: int | None = None) -> dict:
    stmt = select(orchestration).where(
        orchestration.c.tenant_id == tenant_id, orchestration.c.flow_code == flow_code,
        orchestration.c.status == "published")
    if flow_version is not None:
        stmt = stmt.where(orchestration.c.version == flow_version)
    row = session.execute(
        stmt.order_by(orchestration.c.version.desc()).limit(1)).mappings().first()
    if row is None:
        raise ConfigError(
            f"流程不存在: tenant={tenant_id} flow={flow_code} version={flow_version}")

    if row['format_version'] != 1:
        raise ConfigError('原生编排禁止进入旧节点执行链')
    n = orchestration_node.c
    records = session.execute(select(orchestration_node).where(
        n.tenant_id == tenant_id, n.flow_code == flow_code, n.version == row['version']
    ).order_by(n.position)).mappings()
    graph = dict(row['options'], entry=row['entry'], edges=row['edges'], nodes=[])
    for record in records:
        node = dict(record['config'], id=record['node_code'], type=record['node_type'])
        if record['handler_key'] is not None:
            node['agent' if node['type'] == 'AGENT' else 'function'] = record['handler_key']
        graph['nodes'].append(node)
    if snapshot_digest(graph) != row['sha256']:
        raise ConfigError('编排主表与节点内容不匹配，请重新发布版本')
    agents = _resolve_agents(session, tenant_id)
    try:
        validate_flow_graph(graph, known_agents=set(agents), known_functions=RULE_NAMES,
                            known_conditions=CONDITION_NAMES)
    except FlowGraphError as exc:
        raise ConfigError(f"流程定义无效: {exc}") from exc

    return {
        "tenant_id": tenant_id, "flow_code": flow_code, "flow_version": row["version"],
        "graph": graph, "agents": agents,
    }
