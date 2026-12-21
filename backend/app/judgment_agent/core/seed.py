import hashlib
import json
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from judgment_agent.core.flow_graph import FlowGraphError, validate_flow_graph
from judgment_agent.core.seed_data import (
    CONDITION_NAMES,
    DEMO_TENANT,
    FLOW_CODE,
    RULE_NAMES,
    SEED_AGENTS,
    SEED_CAPABILITIES,
    SEED_MODELS,
    build_flow_v1_graph,
)
from judgment_agent.core.tables import (
    agent,
    agent_version,
    capability,
    capability_version,
    model,
    orchestration,
    orchestration_node,
)

__all__ = ["DEMO_TENANT", "SeedResult", "publish_flow", "seed_demo"]


@dataclass(frozen=True)
class SeedResult:
    inserted: dict[str, int] = field(default_factory=dict)
    existing: dict[str, int] = field(default_factory=dict)


def _graph_digest(graph: dict) -> str:
    raw = json.dumps(graph, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _insert(session: Session, table, rows: list[dict]) -> tuple[int, int]:
    if not rows:
        return 0, 0
    purposes = {
        'model': '模型调用参数及凭证引用', 'agent': '智能体角色标识',
        'agent_version': '版本化角色指令与能力绑定', 'capability': '可复用能力标识及类型',
        'capability_version': '版本化能力调用配置', 'orchestration': '研判流程编排版本',
        'orchestration_node': '研判流程节点配置',
    }
    rows = [{'remark': purposes[table.name], **row} for row in rows]
    stmt = insert(table).values(rows).on_conflict_do_nothing().returning(
        *table.primary_key.columns)
    inserted = len(session.execute(stmt).all())
    return inserted, len(rows) - inserted


def split_graph(tenant_id, flow_code, version, graph):
    key = {"tenant_id": tenant_id, "flow_code": flow_code, "version": version}
    header = dict(key, entry=graph['entry'], edges=graph['edges'], status='published',
                  options={k:v for k,v in graph.items() if k not in ('entry','edges','nodes')},
                  sha256=_graph_digest(graph))
    nodes = []
    for position, item in enumerate(graph['nodes']):
        config = dict(item)
        kind = config.pop('type')
        handler = config.pop({'AGENT':'agent','FUNCTION':'function'}.get(kind, ''), None)
        nodes.append(dict(key, node_code=config.pop('id'), node_type=kind,
                          handler_key=handler, position=position, config=config))
    return header, nodes


def seed_demo(session: Session) -> SeedResult:
    header, nodes = split_graph(DEMO_TENANT, FLOW_CODE, 1, build_flow_v1_graph())
    sources = [
        ("model", model, SEED_MODELS),
        ("agent", agent, [{"tenant_id": DEMO_TENANT, "code": a["agent_code"]} for a in SEED_AGENTS]),
        ("agent_version", agent_version, SEED_AGENTS),
        ("capability", capability, [
            {"tenant_id": DEMO_TENANT, "code": c["capability_code"],
             "kind": "mcp" if c["capability_code"] == "data-search-mcp" else "tool"}
            for c in SEED_CAPABILITIES]),
        ("capability_version", capability_version, SEED_CAPABILITIES),
        ('orchestration', orchestration, [header]),
        ('orchestration_node', orchestration_node, nodes),
    ]
    inserted_counts: dict[str, int] = {}
    existing_counts: dict[str, int] = {}
    for name, table, rows in sources:
        inserted, existing = _insert(session, table, rows)
        inserted_counts[name], existing_counts[name] = inserted, existing
    return SeedResult(inserted_counts, existing_counts)


def install_demo_http_query(session: Session) -> None:
    """单独为已有的演示租户追加查询能力和判别版本，不改旧快照。"""
    code = 'query_arrivals'
    cfg = {"service": 'business', "method": 'GET', "path": '/demo/arrivals/{event_id}',
               "parameter": 'event_id', "binding": 'event_id', "description": '按事件编号查模拟港区玉米到港量（吨）及环比'}
    session.execute(insert(capability).values(tenant_id='demo', code=code, kind='http').on_conflict_do_nothing())
    session.execute(insert(capability_version).values(tenant_id='demo', capability_code=code,
                    version=1, status='published', config=cfg).on_conflict_do_nothing())
    a = agent_version.c
    row = dict(session.execute(select(agent_version).where(a.tenant_id == 'demo',
               a.agent_code == 'classifier', a.version == 1, a.status == 'published')).mappings().one())
    row.update(version=2, capabilities=[*row['capabilities'], code], model_code='qwen3.6-plus', model_version=1,
               instructions=row['instructions'] + '\n用到港量查询工具核实本次事件，在 reason 引用返回的吨数与环比，标注模拟数据。')
    session.execute(insert(agent_version).values(**row).on_conflict_do_nothing())
    from judgment_agent.core.snapshot import build_snapshot
    spec = build_snapshot(session, tenant_id='demo', flow_code='corn-judgment')['agents']['classifier']
    expected = {"code": code, "kind": 'http', "version": 1, "config": cfg}
    if spec['version'] != 2 or expected not in spec['capabilities'] or spec['instructions'] != row['instructions']:
        raise ValueError('已存在不同版本，停止安装')


def stage_corn_draft(session, *, version):
    """Stage only the three-agent pilot. Never change published selection or role versions."""
    from judgment_agent.core.seed_data import corn_draft_nodes
    from judgment_agent.core.snapshot import native_definition, snapshot_digest

    key = {'tenant_id': DEMO_TENANT, 'flow_code': FLOW_CODE, 'version': version}
    roles = session.scalars(select(agent_version.c.agent_code).where(
        agent_version.c.tenant_id == DEMO_TENANT, agent_version.c.status == 'published'))
    refs = {'agent_id': set(roles)}
    rows = corn_draft_nodes()
    expected = native_definition(key, rows, refs, {})
    digest = snapshot_digest(expected)
    with session.begin_nested():
        stmt = insert(orchestration).values(**key, format_version=2, status='draft', options={},
            flow_name='玉米事件研判试点', remark='事件判别、影响路径、走势初判；不写业务库', sha256=digest)
        created = session.scalar(stmt.on_conflict_do_nothing().returning(orchestration.c.version))
        if created is not None:
            session.execute(insert(orchestration_node).values([{**key, **row} for row in rows]))
        header = session.execute(select(orchestration).filter_by(**key).with_for_update()).mappings().one()
        if header['status'] != 'draft' or header['format_version'] != 2 or header['sha256'] != digest:
            raise FlowGraphError('版本已占用，禁止覆盖')
        stored = session.execute(select(orchestration_node).filter_by(**key)).mappings()
        if native_definition(key, stored, refs, header['options']) != expected:
            raise FlowGraphError('草稿回读不一致')
    return digest


def publish_native(session, key, records, refs, *, options=None, flow_name=None, remark=None):
    from judgment_agent.core.snapshot import load_native, native_definition, snapshot_digest

    rows = list(records)
    fields = ('node_code', 'node_type', 'parent_code', 'slot', 'position', 'config', 'contract', 'node_name', 'remark')
    for row in rows:
        if row.keys() - set(fields) - key.keys():
            raise FlowGraphError(f"{row.get('node_code')} 存在非法节点字段")
    frozen = native_definition(key, rows, refs, {} if options is None else options)
    digest = snapshot_digest(frozen)
    with session.begin_nested():
        stmt = insert(orchestration).values(**key, format_version=2, options=frozen['options'],
            sha256=digest, published_at=func.now(), flow_name=flow_name, remark=remark)
        created = session.scalar(stmt.on_conflict_do_nothing().returning(orchestration.c.version))
        if created is not None:
            values = [{**key, **{field: row.get(field) for field in fields}, 'contract': row.get('contract') or {}}
                      for row in rows]
            session.execute(insert(orchestration_node).values(values))
        if load_native(session, key, refs) != frozen:
            raise FlowGraphError('已发布版本内容冲突')
    return digest


def publish_flow(session: Session, *, tenant_id: str, flow_code: str, graph: dict) -> int:
    agents = set(session.execute(
        select(agent.c.code).where(agent.c.tenant_id == tenant_id)).scalars())
    try:
        validate_flow_graph(graph, known_agents=agents, known_functions=RULE_NAMES,
                            known_conditions=CONDITION_NAMES)
    except FlowGraphError as exc:
        raise ValueError(f"流程发布前校验失败: {exc}") from exc
    current = session.scalar(
        select(func.coalesce(func.max(orchestration.c.version), 0)).where(
            orchestration.c.tenant_id == tenant_id, orchestration.c.flow_code == flow_code))
    version = int(current) + 1
    header, nodes = split_graph(tenant_id, flow_code, version, graph)
    session.execute(insert(orchestration).values(header))
    session.execute(insert(orchestration_node), nodes)
    return version
