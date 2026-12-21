# 历史计划（已废止，禁止执行）｜配置驱动研判基座联调演示

> 本文件仅保留旧版实现依据。以下任务、命令与代码均不适用于本轮迁移。唯一有效计划为 [2026-12-21 Agno 原生基座实施计划](./2026-12-21-jf-agent-pipeline-demo.md)。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `backend/app/judgment_agent/` 实现配置驱动的研判主链演示（DEMO-01～05），含独立 `demo/business_service/`、本地测试 MCP 服务与本地演示页，覆盖场景 A 主链、B 配置隔离、C 分支/试运行、D 故障与第 12 单元恢复。

**Architecture:** PostgreSQL 的 `phase2` schema 存版本化配置表与运行表（flow_run / flow_job / flow_wait / run_event / dry_draft）；`core/` 负责配置、图校验、快照、种子；`runtime/` 用 PostgreSQL 队列 + 租约 + 统一执行器按节点类型（AGENT/FUNCTION/HUMAN）推进并按计划汇合；`agents/ models/ skills/ tools/` 只按快照与注册名装配；业务数据只经 HTTP 访问独立进程 `demo/business_service/`，删除该目录后核心包仍可导入。

**Tech Stack:** Python 3.13、Agno 3.3.5、SQLAlchemy 2.1.10 + psycopg 3.3.10、FastAPI 0.168.3、Pydantic 2.14、httpx、PyYAML 6.0.5、pytest、ruff。

**Spec:** `openspec/changes/jf-agent-pipeline-demo/proposal.md`、`openspec/changes/jf-agent-pipeline-demo/design.md`、`openspec/changes/jf-agent-pipeline-demo/tasks.md`、`openspec/changes/jf-agent-pipeline-demo/specs/*/spec.md`

## Global Constraints

- 不新增三方包（只用 `backend/uv.lock` 已锁定依赖）；首次执行 `cd backend && uv sync --frozen`。
- Python `>=3.13,<3.14`；ruff `line-length = 100`；新测试位于 `backend/tests/test_*.py`，先红后绿。
- 所有 pytest 命令在 `backend` 目录执行：`uv run --frozen pytest tests/test_x.py -q`。
- 需要 PostgreSQL 的测试用环境变量 `JUDGMENT_TEST_DSN` 指向隔离测试库，未设置时 `pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")`，不伪装通过。
- 不修改 `inventory` Workflow、`demo.py` 默认行为、`backend/opsx/`；不引入 DeerFlow/Redis/Langfuse/pgvector。
- 禁止 `eval`/`exec`/任意 SQL/任意命令执行；字段、状态、默认值变更必须同步 `design.md` 与回归用例（`docs/architecture/implicit-contracts.md`）。
- 本计划只在 OPSX 六阶段审批完成后的 `executing-plans` 阶段执行；不得在其它阶段提前改代码。
- 提交信息格式 `<type>: <描述>`；基线分支 `feat/jf-agent-pipeline-demo`。

## File Structure

| 路径 | 职责 |
| --- | --- |
| `backend/config/application.yaml` | 部署参数分组；凭证只写环境变量名 |
| `backend/app/judgment_agent/core/` | `config.py` 配置、`tables.py` 表、`db.py` 引擎、`flow_graph.py` 图校验、`seed_data.py` 种子数据、`seed.py` 幂等种子/发布、`snapshot.py` 快照 |
| `backend/app/judgment_agent/skills/` | `resolver.py` 可信根解析；`judgment-demo/`、`corn-analysis-demo/` 两个 SKILL.md |
| `backend/app/judgment_agent/tools/` | `registry.py` 工具注册表、`indicator.py` 离线指标、`mcp_client.py` MCP 客户端、`authz.py` 权限交集、`business_http.py` 业务 HTTP 适配 |
| `backend/app/judgment_agent/models/` | `offline.py` 离线 Agno 模型、`registry.py` 模型工厂 |
| `backend/app/judgment_agent/agents/factory.py` | 按快照创建 Agno Agent |
| `backend/app/judgment_agent/validators/` | `contracts.py` 节点输出契约、`mapping.py` 字段白名单 |
| `backend/app/judgment_agent/observability/` | `redact.py` 脱敏、`events.py` run_event 写入 |
| `backend/app/judgment_agent/workflows/` | `conditions.py` 条件注册、`rules.py` 确定性规则 |
| `backend/app/judgment_agent/runtime/` | `dryrun.py` 试运行 sink、`executor.py` 执行器、`queue.py` 队列、`engine.py` 推进、`waits.py` 人工决定、`dispatch.py` 报到派发、`recovery.py` 恢复、`worker.py` Worker |
| `backend/app/judgment_agent/auth/context.py` | 本地令牌 → `(tenant_id, user_id, role)` |
| `backend/app/judgment_agent/api/routes.py` | `/demo/*` FastAPI 路由 |
| `backend/app/judgment_agent/main.py` | 保留 AgentOS 挂载并 include 路由 |
| `backend/app/judgment_agent/web/index.html` | 本地演示页（原生 HTML+JS） |
| `demo/business_service/` | 独立业务服务（FastAPI + `mock_business` schema） |
| `demo/local_mcp_server/` | 独立本地测试 MCP 服务（25 个工具） |
| `backend/tests/` | 所有单元/集成/验收测试 |

---

<!-- openspec-task: 1.1 -->
### Task 1: 部署配置 application.yaml 与 core/config.py

**Files:**
- Create: `backend/config/application.yaml`
- Create: `backend/app/judgment_agent/core/config.py`
- Test: `backend/tests/test_core_config.py`

**Interfaces:**
- Produces: `AppConfig`（`database/queue/mcp/business/features`）、`ConfigError`、`load_config(path: Path | None = None) -> AppConfig`、`resolve_secret_ref(ref: str | None) -> str | None`、`require_env(name: str) -> str`。

- [ ] **Step 1: 写失败测试**

```python
import pytest
from judgment_agent.core.config import ConfigError, load_config, resolve_secret_ref


def test_defaults_from_yaml():
    cfg = load_config()
    assert cfg.queue.max_concurrent_units == 4
    assert cfg.queue.lease_seconds == 30
    assert cfg.mcp.timeout_seconds == 60.0
    assert cfg.features.allow_real_model is False


def test_env_override(monkeypatch):
    monkeypatch.setenv("JUDGMENT_QUEUE__MAX_CONCURRENT_UNITS", "2")
    assert load_config().queue.max_concurrent_units == 2


def test_secret_ref(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    assert resolve_secret_ref("env:DEEPSEEK_API_KEY") == "k"


def test_secret_ref_missing(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        resolve_secret_ref("env:DEEPSEEK_API_KEY")
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_core_config.py -q`
Expected: FAIL，`ModuleNotFoundError: No module named 'judgment_agent.core.config'`

- [ ] **Step 3: 实现**

```yaml
# backend/config/application.yaml
queue:
  max_concurrent_units: 4
  lease_seconds: 30
  max_attempts: 3
mcp:
  endpoint_env: DATA_SEARCH_MCP_ENDPOINT
  token_env: DATA_SEARCH_MCP_TOKEN
  timeout_seconds: 60
business:
  base_url_env: DEMO_BUSINESS_URL
  token_env: DEMO_BUSINESS_TOKEN
  timeout_seconds: 5
features:
  allow_real_model: false
  enable_demo_ui: true
```

```python
# backend/app/judgment_agent/core/config.py
import copy
import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError


class ConfigError(ValueError):
    pass


class DatabaseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dsn_env: str = "JUDGMENT_DATABASE_DSN"
    business_dsn_env: str = "JUDGMENT_BUSINESS_DSN"


class QueueConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_concurrent_units: int = 4
    lease_seconds: int = 30
    max_attempts: int = 3


class McpConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint_env: str = "DATA_SEARCH_MCP_ENDPOINT"
    token_env: str = "DATA_SEARCH_MCP_TOKEN"
    timeout_seconds: float = 60.0


class BusinessConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_url_env: str = "DEMO_BUSINESS_URL"
    token_env: str = "DEMO_BUSINESS_TOKEN"
    timeout_seconds: float = 5.0


class FeatureFlags(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow_real_model: bool = False
    enable_demo_ui: bool = True


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    database: DatabaseConfig = DatabaseConfig()
    queue: QueueConfig = QueueConfig()
    mcp: McpConfig = McpConfig()
    business: BusinessConfig = BusinessConfig()
    features: FeatureFlags = FeatureFlags()


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "application.yaml"


def _apply_env(data: dict) -> dict:
    out = copy.deepcopy(data)
    for key, raw in os.environ.items():
        if not key.startswith("JUDGMENT_") or key == "JUDGMENT_CONFIG_PATH":
            continue
        parts = key.removeprefix("JUDGMENT_").lower().split("__")
        node = out
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = raw
    return out


def load_config(path: Path | None = None) -> AppConfig:
    cfg_path = path or Path(os.environ.get("JUDGMENT_CONFIG_PATH", DEFAULT_CONFIG_PATH))
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    try:
        return AppConfig.model_validate(_apply_env(data or {}))
    except ValidationError as exc:
        raise ConfigError(f"配置无效: {exc}") from exc


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"缺少环境变量 {name}")
    return value


def resolve_secret_ref(ref: str | None) -> str | None:
    if ref is None:
        return None
    if not ref.startswith("env:"):
        raise ConfigError(f"凭证引用必须是 env:NAME 形式: {ref}")
    return require_env(ref.removeprefix("env:"))
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_core_config.py -q` → `4 passed`
```bash
git add backend/config/application.yaml backend/app/judgment_agent/core/config.py backend/tests/test_core_config.py
git commit -m "feat: 增加研判演示部署配置与加载校验"
```

---

<!-- openspec-task: 1.2 -->
### Task 2: phase2 表模型与数据库初始化

**Files:**
- Create: `backend/app/judgment_agent/core/tables.py`
- Create: `backend/app/judgment_agent/core/db.py`
- Create: `backend/tests/conftest.py`
- Test: `backend/tests/test_core_db.py`

**Interfaces:**
- Consumes: `AppConfig`、`require_env`（Task 1）。
- Produces: `SCHEMA = "phase2"`、`metadata` 与全部表对象、`Db(engine, session_factory)`、`create_db(config) -> Db`、`create_schema(db) -> None`；测试 fixture `db`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_core_db.py
import pytest
from sqlalchemy import inspect

from judgment_agent.core.config import AppConfig, ConfigError
from judgment_agent.core.db import create_db


def test_schema_has_all_tables(db):
    names = set(inspect(db.engine).get_table_names(schema="phase2"))
    expected = {
        "model", "agent", "agent_version", "capability", "capability_version",
        "flow_definition", "flow_run", "flow_job", "flow_wait", "run_event", "dry_draft",
    }
    assert expected <= names


def test_missing_dsn_rejected(monkeypatch):
    monkeypatch.delenv("JUDGMENT_DATABASE_DSN", raising=False)
    with pytest.raises(ConfigError):
        create_db(AppConfig())
```

```python
# backend/tests/conftest.py
import os
import sys
from pathlib import Path

import pytest

from judgment_agent.core.config import load_config
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.core.tables import metadata

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(scope="session")
def _db():
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    os.environ["JUDGMENT_DATABASE_DSN"] = dsn
    db = create_db(load_config())
    create_schema(db)
    yield db
    db.engine.dispose()


@pytest.fixture
def db(_db):
    with _db.engine.begin() as conn:
        for table in reversed(list(metadata.sorted_tables)):
            conn.exec_driver_sql(f'TRUNCATE TABLE {table.schema}.{table.name} CASCADE')
    yield _db
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_core_db.py -q`
Expected: FAIL/SKIP；模块不存在时 FAIL（无 `JUDGMENT_TEST_DSN` 时 `test_schema_has_all_tables` 明确 skip，`test_missing_dsn_rejected` 必须失败于导入）

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/core/tables.py
from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, MetaData, Table, Text, UniqueConstraint,
    func, text,
)
from sqlalchemy.dialects.postgresql import JSONB

SCHEMA = "phase2"
metadata = MetaData(schema=SCHEMA)
_now = lambda: func.now()  # noqa: E731


def _ts(name: str, nullable: bool = True):
    return Column(name, DateTime(timezone=True), nullable=nullable, server_default=text("now()"))


model = Table(
    "model", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("code", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("provider", Text, nullable=False),
    Column("model_id", Text, nullable=False),
    Column("credential_ref", Text),
    Column("base_url_env", Text),
    Column("params", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("authorized", Boolean, nullable=False, server_default=text("false")),
    Column("status", Text, nullable=False, server_default=text("'published'")),
)

agent = Table(
    "agent", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("code", Text, primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

agent_version = Table(
    "agent_version", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("agent_code", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("instructions", Text, nullable=False),
    Column("model_code", Text, nullable=False),
    Column("model_version", Integer, nullable=False),
    Column("skills", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("capabilities", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("params", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", Text, nullable=False, server_default=text("'published'")),
    ForeignKeyConstraint(["tenant_id", "agent_code"], [agent.c.tenant_id, agent.c.code]),
)

capability = Table(
    "capability", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("code", Text, primary_key=True),
    Column("kind", Text, nullable=False),
)

capability_version = Table(
    "capability_version", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("capability_code", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("config", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", Text, nullable=False, server_default=text("'published'")),
    ForeignKeyConstraint(["tenant_id", "capability_code"], [capability.c.tenant_id, capability.c.code]),
)

flow_definition = Table(
    "flow_definition", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("flow_code", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("graph", JSONB, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'published'")),
    Column("sha256", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

flow_run = Table(
    "flow_run", metadata,
    Column("run_id", Text, primary_key=True),
    Column("tenant_id", Text, nullable=False),
    Column("user_id", Text, nullable=False),
    Column("event_id", Text, nullable=False),
    Column("flow_code", Text, nullable=False),
    Column("flow_version", Integer, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("snapshot_sha256", Text, nullable=False),
    Column("mode", Text, nullable=False),
    Column("language", Text, nullable=False, server_default=text("'zh'")),
    Column("status", Text, nullable=False, server_default=text("'created'")),
    Column("state", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("handoff_status", Text),
    Column("error", JSONB),
    Column("joined_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

flow_job = Table(
    "flow_job", metadata,
    Column("job_id", Text, primary_key=True),
    Column("run_id", Text, nullable=False),
    Column("node_id", Text, nullable=False),
    Column("unit_key", Text, nullable=False),
    Column("topic_no", Integer),
    Column("analyst_id", Text),
    Column("task_version", Text),
    Column("agent_code", Text),
    Column("status", Text, nullable=False, server_default=text("'queued'")),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("max_attempts", Integer, nullable=False),
    Column("idempotency_key", Text, nullable=False),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("result", JSONB),
    Column("error", JSONB),
    Column("leased_until", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("run_id", "unit_key"),
)

flow_wait = Table(
    "flow_wait", metadata,
    Column("wait_id", Text, primary_key=True),
    Column("run_id", Text, nullable=False),
    Column("node_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'pending'")),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("decision", JSONB),
    Column("decided_by", Text),
    Column("decided_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("run_id", "node_id"),
)

run_event = Table(
    "run_event", metadata,
    Column("event_id", BigInteger, primary_key=True, autoincrement=True),
    Column("run_id", Text, nullable=False),
    Column("node_id", Text),
    Column("unit_key", Text),
    Column("kind", Text, nullable=False),
    Column("level", Text, nullable=False, server_default=text("'info'")),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

dry_draft = Table(
    "dry_draft", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("run_id", Text, primary_key=True),
    Column("draft_key", Text, primary_key=True),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
```

```python
# backend/app/judgment_agent/core/db.py
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from judgment_agent.core.config import AppConfig, require_env
from judgment_agent.core.tables import SCHEMA, metadata


@dataclass(frozen=True)
class Db:
    engine: Engine
    session_factory: sessionmaker[Session]


def create_db(config: AppConfig) -> Db:
    dsn = require_env(config.database.dsn_env)
    engine = create_engine(dsn, pool_pre_ping=True)
    return Db(engine, sessionmaker(engine, expire_on_commit=False))


def create_schema(db: Db) -> None:
    with db.engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
        metadata.create_all(conn, checkfirst=True)
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `JUDGMENT_TEST_DSN=postgresql+psycopg://... uv run --frozen pytest tests/test_core_db.py -q` → `2 passed`（无 DB 时 1 passed, 1 skipped）
```bash
git add backend/app/judgment_agent/core/tables.py backend/app/judgment_agent/core/db.py backend/tests/conftest.py backend/tests/test_core_db.py
git commit -m "feat: 建立研判演示 phase2 表模型与测试库夹具"
```

---

<!-- openspec-task: 1.3 -->
### Task 3: 流程定义图校验 core/flow_graph.py

**Files:**
- Create: `backend/app/judgment_agent/core/flow_graph.py`
- Test: `backend/tests/test_flow_graph.py`

**Interfaces:**
- Produces: `FlowGraphError(ValueError)`、`NODE_TYPES`、`validate_flow_graph(graph: dict, *, known_agents: Iterable[str], known_functions: Iterable[str], known_conditions: Iterable[str]) -> None`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_flow_graph.py
import copy

import pytest

from judgment_agent.core.flow_graph import FlowGraphError, validate_flow_graph

BASE = {
    "entry": "a",
    "nodes": [
        {"id": "a", "type": "FUNCTION", "function": "r1"},
        {"id": "b", "type": "FUNCTION", "function": "r2"},
    ],
    "edges": [{"from": "a", "to": "b"}],
}
KW = dict(known_agents={"clf"}, known_functions={"r1", "r2"}, known_conditions={"decision"})


def test_valid_graph():
    validate_flow_graph(BASE, **KW)


@pytest.mark.parametrize("mutate", [
    lambda g: g["nodes"].append({"id": "c", "type": "FUNCTION", "function": "nope"}),
    lambda g: g["nodes"].append({"id": "c", "type": "AGENT", "agent": "ghost"}),
    lambda g: g["edges"].append({"from": "a", "to": "b", "condition": {"name": "ghost"}}),
    lambda g: g["edges"].append({"from": "b", "to": "a"}),
    lambda g: g["nodes"].append({"id": "c", "type": "HUMAN"}),
    lambda g: g.__setitem__("entry", "missing"),
    lambda g: (g["nodes"].extend([
        {"id": "c", "type": "FUNCTION", "function": "r1"},
        {"id": "d", "type": "FUNCTION", "function": "r2"},
    ]), g["edges"].extend([
        {"from": "a", "to": "c"}, {"from": "b", "to": "d"}, {"from": "c", "to": "d"},
    ])),
])
def test_invalid_graphs_rejected(mutate):
    graph = copy.deepcopy(BASE)
    mutate(graph)
    with pytest.raises(FlowGraphError):
        validate_flow_graph(graph, **KW)
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_flow_graph.py -q`
Expected: FAIL，`ModuleNotFoundError: judgment_agent.core.flow_graph`

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/core/flow_graph.py
from collections import defaultdict, deque
from collections.abc import Iterable

NODE_TYPES = frozenset({"AGENT", "FUNCTION", "HUMAN"})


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
        if node.get("join") not in (None, "all"):
            issues.append(f"{node_id}: 仅支持 join=all")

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
        if len(incoming[node_id]) > 1 and node.get("join") != "all":
            issues.append(f"{node_id}: 多入边必须声明 join=all")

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


def _reverse(outgoing: dict[str, set[str]]) -> dict[str, set[str]]:
    rev: dict[str, set[str]] = defaultdict(set)
    for src, dsts in outgoing.items():
        for dst in dsts:
            rev[dst].add(src)
    return rev


def _bfs(start: str, edges: dict[str, set[str]]) -> set[str]:
    seen, queue = {start}, deque([start])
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
```

> 注：`known_agents` 在 seed 的流程图中用 `fan_out: "units"` 的节点不需要固定 `agent`，由单元携带并再次校验。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_flow_graph.py -q` → 全通过
```bash
git add backend/app/judgment_agent/core/flow_graph.py backend/tests/test_flow_graph.py
git commit -m "feat: 增加流程定义受限图校验"
```

---

<!-- openspec-task: 1.4 -->
### Task 4: 幂等演示种子与发布函数 core/seed.py

**Files:**
- Create: `backend/app/judgment_agent/core/seed_data.py`
- Create: `backend/app/judgment_agent/core/seed.py`
- Test: `backend/tests/test_seed.py`

**Interfaces:**
- Consumes: `validate_flow_graph`（Task 3）、`metadata` 表（Task 2）、`CONDITIONS`/`RULES` 名字集合（Task 18 前用 `seed_data.py` 常量 `CONDITION_NAMES`/`RULE_NAMES`，Task 18 改为引用注册表）。
- Produces: `DEMO_TENANT = "demo"`、`SeedResult`、`seed_demo(session) -> SeedResult`、`publish_flow(session, *, tenant_id, flow_code, graph) -> int`、`build_flow_v1_graph() -> dict`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_seed.py
from sqlalchemy import func, select

from judgment_agent.core.seed import DEMO_TENANT, publish_flow, seed_demo
from judgment_agent.core.seed_data import build_flow_v1_graph
from judgment_agent.core.tables import agent_version, flow_definition, model


def test_seed_is_idempotent(db):
    with db.session_factory() as session:
        first = seed_demo(session)
        session.commit()
        second = seed_demo(session)
        session.commit()
    assert first.inserted["model"] > 0
    assert sum(second.inserted.values()) == 0


def test_publish_flow_increments_version(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        version = publish_flow(session, tenant_id=DEMO_TENANT, flow_code="corn-judgment",
                                graph=build_flow_v1_graph())
        session.commit()
        count = session.scalar(select(func.count()).select_from(flow_definition).where(
            flow_definition.c.flow_code == "corn-judgment"))
    assert version >= 2 and count == version


def test_seed_has_offline_model_and_agents(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        rows = session.execute(select(model.c.code, model.c.provider)).all()
        agents = session.execute(select(agent_version.c.agent_code)).scalars().all()
    assert ("offline-mock", "offline") in rows
    assert {"classifier", "graph_analyst", "initial_judge", "topic_splitter",
            "market_analyst", "data_analyst", "cross_analyst", "card_checker"} <= set(agents)
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_seed.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

`seed_data.py` 提供 `CONDITION_NAMES = ("related", "confidence_gte", "confidence_lt", "decision")`、`RULE_NAMES = ("release_decision", "ensure_task", "read_baseline", "build_assignment_plan", "assemble_forms", "finalize_handoff", "end_unrelated")`，以及 `SEED_MODELS`、`SEED_AGENTS`、`SEED_CAPABILITIES`、`build_flow_v1_graph()`：

```python
# backend/app/judgment_agent/core/seed_data.py（节选，其余同结构）
DEMO_TENANT = "demo"
FLOW_CODE = "corn-judgment"
TOOL_NAMES_25 = (
    "date_query", "price_quote", "futures_main_contract", "futures_quote", "spot_price",
    "inventory_query", "inventory_history", "port_arrival_query", "port_arrival_history",
    "shipment_query", "production_query", "consumption_query", "import_export_query",
    "policy_news_query", "weather_query", "freight_index_query", "basis_query", "spread_query",
    "warehouse_receipt_query", "crusher_operating_rate_query", "sector_flow_query",
    "positions_query", "calendar_query", "market_order_execute", "raw_sql_query",
)
MCP_WHITELIST_23 = TOOL_NAMES_25[:23]

SEED_MODELS = [
    {"tenant_id": "demo", "code": "offline-mock", "version": 1, "provider": "offline",
     "model_id": "offline-mock", "credential_ref": None, "base_url_env": None,
     "params": {}, "authorized": True, "status": "published"},
    {"tenant_id": "demo", "code": "deepseek-pro", "version": 1, "provider": "deepseek",
     "model_id": "deepseek-v4-pro-0813", "credential_ref": "env:DEEPSEEK_API_KEY",
     "base_url_env": "DEEPSEEK_BASE_URL", "params": {}, "authorized": False, "status": "published"},
]


def _agents():
    common = {"skills": [], "capabilities": [], "params": {}, "status": "published"}
    return [
        {"tenant_id": "demo", "agent_code": "classifier", "version": 1, "instructions":
         "按 judgment-demo Skill 判别事件是否相关并给出置信度，仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": ["judgment-demo"],
         "capabilities": ["calculator"], **common},
        {"tenant_id": "demo", "agent_code": "graph_analyst", "version": 1,
         "instructions": "输出影响路径（相关节点与边），仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": [],
         "capabilities": ["graph-http"], **common},
        {"tenant_id": "demo", "agent_code": "initial_judge", "version": 1,
         "instructions": "综合判别与影响路径给出走势初判与置信度，仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": [],
         "capabilities": [], **common},
        {"tenant_id": "demo", "agent_code": "topic_splitter", "version": 1,
         "instructions": "按底数拆题，题数不超过基线 split_limit，仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": [],
         "capabilities": [], **common},
        {"tenant_id": "demo", "agent_code": "market_analyst", "version": 1,
         "instructions": "按分配题号用价格工具分析，仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": [],
         "capabilities": ["data-search-mcp"], **common},
        {"tenant_id": "demo", "agent_code": "data_analyst", "version": 1,
         "instructions": "按 corn-analysis-demo Skill 查询 C51 并核对单位时点，仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": ["corn-analysis-demo"],
         "capabilities": ["indicator", "data-search-mcp"], **common},
        {"tenant_id": "demo", "agent_code": "cross_analyst", "version": 1,
         "instructions": "交叉研判八组表单并出卡，仅输出 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": [],
         "capabilities": [], **common},
        {"tenant_id": "demo", "agent_code": "card_checker", "version": 1,
         "instructions": "核对出卡结果，输出 decision=pass|revise 的 JSON。",
         "model_code": "offline-mock", "model_version": 1, "skills": [],
         "capabilities": [], **common},
    ]


def _capabilities():
    return [
        {"tenant_id": "demo", "capability_code": "calculator", "version": 1, "status": "published",
         "config": {"include": ["divide", "multiply", "subtract"]}},
        {"tenant_id": "demo", "capability_code": "indicator", "version": 1, "status": "published",
         "config": {"fixtures": {"C51": {"value": 2380, "unit": "元/吨", "source": "SYNTHETIC"}}}},
        {"tenant_id": "demo", "capability_code": "graph-http", "version": 1, "status": "published",
         "config": {"transport": "synthetic"}},
        {"tenant_id": "demo", "capability_code": "data-search-mcp", "version": 1,
         "status": "published",
         "config": {"alias": "data-search-mcp", "transport": "streamable-http",
                    "endpoint_env": "DATA_SEARCH_MCP_ENDPOINT", "credential_ref": "env:DATA_SEARCH_MCP_TOKEN",
                    "timeout_seconds": 60, "whitelist": list(MCP_WHITELIST_23),
                    "role_scopes": {"market_analyst": ["price_quote", "futures_main_contract", "futures_quote"],
                                    "data_analyst": ["inventory_query", "port_arrival_query", "inventory_history"]}}},
    ]


def build_flow_v1_graph() -> dict:
    return {
        "entry": "classify",
        "nodes": [
            {"id": "classify", "type": "AGENT", "agent": "classifier"},
            {"id": "graph_path", "type": "AGENT", "agent": "graph_analyst"},
            {"id": "initial_judge", "type": "AGENT", "agent": "initial_judge", "join": "all"},
            {"id": "release_gate", "type": "FUNCTION", "function": "release_decision",
             "params": {"threshold": 80}},
            {"id": "end_unrelated", "type": "FUNCTION", "function": "end_unrelated"},
            {"id": "human_confirm", "type": "HUMAN", "params": {"role": "reviewer"}},
            {"id": "ensure_task", "type": "FUNCTION", "function": "ensure_task"},
            {"id": "read_baseline", "type": "FUNCTION", "function": "read_baseline"},
            {"id": "split_topics", "type": "AGENT", "agent": "topic_splitter"},
            {"id": "collect_reports", "type": "HUMAN", "params": {"kind": "report"}},
            {"id": "plan_assignment", "type": "FUNCTION", "function": "build_assignment_plan"},
            {"id": "analyst_units", "type": "AGENT", "fan_out": "units", "join": "all"},
            {"id": "assemble_forms", "type": "FUNCTION", "function": "assemble_forms"},
            {"id": "cross_review", "type": "AGENT", "agent": "cross_analyst"},
            {"id": "check_card", "type": "AGENT", "agent": "card_checker"},
            {"id": "revise_card", "type": "AGENT", "agent": "cross_analyst"},
            {"id": "recheck_card", "type": "AGENT", "agent": "card_checker"},
            {"id": "finalize_handoff", "type": "FUNCTION", "function": "finalize_handoff"},
        ],
        "edges": [
            {"from": "classify", "to": "end_unrelated",
             "condition": {"name": "related", "params": {"value": False}}},
            {"from": "classify", "to": "initial_judge",
             "condition": {"name": "related", "params": {"value": True}}},
            {"from": "graph_path", "to": "initial_judge"},
            {"from": "initial_judge", "to": "release_gate"},
            {"from": "release_gate", "to": "ensure_task",
             "condition": {"name": "decision", "params": {"value": "approved"}}},
            {"from": "release_gate", "to": "human_confirm",
             "condition": {"name": "decision", "params": {"value": "needs_human"}}},
            {"from": "release_gate", "to": "end_unrelated",
             "condition": {"name": "decision", "params": {"value": "rejected"}}},
            {"from": "human_confirm", "to": "ensure_task",
             "condition": {"name": "decision", "params": {"value": "approved"}}},
            {"from": "ensure_task", "to": "read_baseline"},
            {"from": "read_baseline", "to": "split_topics"},
            {"from": "split_topics", "to": "collect_reports"},
            {"from": "collect_reports", "to": "plan_assignment"},
            {"from": "plan_assignment", "to": "analyst_units"},
            {"from": "analyst_units", "to": "assemble_forms"},
            {"from": "assemble_forms", "to": "cross_review"},
            {"from": "cross_review", "to": "check_card"},
            {"from": "check_card", "to": "finalize_handoff",
             "condition": {"name": "decision", "params": {"value": "pass"}}},
            {"from": "check_card", "to": "revise_card",
             "condition": {"name": "decision", "params": {"value": "revise"}}},
            {"from": "revise_card", "to": "recheck_card"},
            {"from": "recheck_card", "to": "finalize_handoff"},
        ],
    }
```

```python
# backend/app/judgment_agent/core/seed.py
import hashlib
import json
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from judgment_agent.core.flow_graph import FlowGraphError, validate_flow_graph
from judgment_agent.core.seed_data import (
    CONDITION_NAMES, DEMO_TENANT, FLOW_CODE, RULE_NAMES, SEED_MODELS, _agents, _capabilities,
    build_flow_v1_graph,
)
from judgment_agent.core.tables import (
    agent, agent_version, capability, capability_version, flow_definition, model,
)

__all__ = ["DEMO_TENANT", "SeedResult", "seed_demo", "publish_flow"]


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
    result = session.execute(insert(table).values(rows).on_conflict_do_nothing())
    inserted = result.rowcount or 0
    return inserted, len(rows) - inserted


def seed_demo(session: Session) -> SeedResult:
    sources = {
        "model": SEED_MODELS,
        "agent": [{"tenant_id": DEMO_TENANT, "code": a["agent_code"]} for a in _agents()],
        "agent_version": _agents(),
        "capability": [{"tenant_id": DEMO_TENANT, "code": c["capability_code"], "kind":
                        "mcp" if c["capability_code"] == "data-search-mcp" else "tool"} for c in _capabilities()],
        "capability_version": _capabilities(),
        "flow_definition": [{
            "tenant_id": DEMO_TENANT, "flow_code": FLOW_CODE, "version": 1,
            "graph": build_flow_v1_graph(), "status": "published",
            "sha256": _graph_digest(build_flow_v1_graph()),
        }],
    }
    insert_counts, existing_counts = {}, {}
    for name, rows in sources.items():
        table = getattr(__import__("judgment_agent.core.tables", fromlist=[name]), name)
        inserted, existing = _insert(session, table, rows)
        insert_counts[name], existing_counts[name] = inserted, existing
    return SeedResult(insert_counts, existing_counts)


def publish_flow(session: Session, *, tenant_id: str, flow_code: str, graph: dict) -> int:
    agents = set(session.execute(select(agent.c.code).where(agent.c.tenant_id == tenant_id)).scalars())
    try:
        validate_flow_graph(graph, known_agents=agents, known_functions=RULE_NAMES,
                            known_conditions=CONDITION_NAMES)
    except FlowGraphError as exc:
        raise ValueError(f"流程发布前校验失败: {exc}") from exc
    current = session.scalar(select(func.coalesce(func.max(flow_definition.c.version), 0)).where(
        flow_definition.c.tenant_id == tenant_id, flow_definition.c.flow_code == flow_code))
    version = int(current) + 1
    session.execute(insert(flow_definition).values(
        tenant_id=tenant_id, flow_code=flow_code, version=version, graph=graph,
        status="published", sha256=_graph_digest(graph)))
    return version
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_seed.py -q`（有隔离库时）→ 全通过
```bash
git add backend/app/judgment_agent/core/seed_data.py backend/app/judgment_agent/core/seed.py backend/tests/test_seed.py
git commit -m "feat: 增加幂等演示种子与流程发布"
```

---

<!-- openspec-task: 1.5 -->
### Task 5: 配置快照解析与冻结 core/snapshot.py

**Files:**
- Create: `backend/app/judgment_agent/core/snapshot.py`
- Test: `backend/tests/test_snapshot.py`

**Interfaces:**
- Consumes: `seed_demo`（Task 4）、表（Task 2）。
- Produces: `ConfigError(ValueError)`、`build_snapshot(session, *, tenant_id, flow_code, flow_version=None) -> dict`、`snapshot_digest(snapshot) -> str`、`agent_spec(snapshot, agent_code) -> dict`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_snapshot.py
import pytest

from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.seed_data import FLOW_CODE
from judgment_agent.core.snapshot import ConfigError, build_snapshot, snapshot_digest


def test_snapshot_resolves_flow_and_agents(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        snap = build_snapshot(session, tenant_id=DEMO_TENANT, flow_code=FLOW_CODE)
    assert snap["flow_version"] == 1
    assert snap["agents"]["classifier"]["model"]["provider"] == "offline"
    assert snap["agents"]["data_analyst"]["skills"] == ["corn-analysis-demo"]
    assert snapshot_digest(snap) == snapshot_digest(snap)


def test_cross_tenant_rejected(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        with pytest.raises(ConfigError):
            build_snapshot(session, tenant_id="other", flow_code=FLOW_CODE)


def test_missing_flow_rejected(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        with pytest.raises(ConfigError):
            build_snapshot(session, tenant_id=DEMO_TENANT, flow_code=FLOW_CODE, flow_version=99)
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_snapshot.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/core/snapshot.py
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from judgment_agent.core.flow_graph import FlowGraphError, validate_flow_graph
from judgment_agent.core.seed_data import CONDITION_NAMES, RULE_NAMES
from judgment_agent.core.tables import (
    agent_version, capability_version, flow_definition, model,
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
            agent_version.c.tenant_id == tenant_id, agent_version.c.status == "published",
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
            capability_version.c.tenant_id == tenant_id, capability_version.c.status == "published")
    ).mappings().all()
    cap_index: dict[str, dict] = {}
    for c in caps:
        cap_index[c["capability_code"]] = dict(c)

    agents: dict[str, dict] = {}
    for code, row in latest.items():
        m = model_index.get((row["model_code"], row["model_version"]))
        if m is None:
            raise ConfigError(f"Agent {code} 引用的模型不存在: {row['model_code']} v{row['model_version']}")
        caps_resolved = []
        for item in row["capabilities"]:
            cap = cap_index.get(item if isinstance(item, str) else item.get("code"))
            if cap is None:
                raise ConfigError(f"Agent {code} 引用的能力不存在: {item!r}")
            caps_resolved.append({
                "code": cap["capability_code"], "version": cap["version"],
                "kind": _kind(session, tenant_id, cap["capability_code"]), "config": cap["config"],
            })
        agents[code] = {
            "version": row["version"], "instructions": row["instructions"],
            "model": {k: m[k] for k in ("code", "version", "provider", "model_id", "credential_ref",
                                        "base_url_env", "params", "authorized")},
            "skills": list(row["skills"]), "capabilities": caps_resolved,
        }
    return agents


def _kind(session: Session, tenant_id: str, capability_code: str) -> str:
    from judgment_agent.core.tables import capability

    return session.scalar(select(capability.c.kind).where(
        capability.c.tenant_id == tenant_id, capability.c.code == capability_code)) or "tool"


def build_snapshot(session: Session, *, tenant_id: str, flow_code: str,
                   flow_version: int | None = None) -> dict:
    stmt = select(flow_definition).where(
        flow_definition.c.tenant_id == tenant_id, flow_definition.c.flow_code == flow_code,
        flow_definition.c.status == "published")
    if flow_version is not None:
        stmt = stmt.where(flow_definition.c.version == flow_version)
    row = session.execute(stmt.order_by(flow_definition.c.version.desc()).limit(1)).mappings().first()
    if row is None:
        raise ConfigError(f"流程不存在: tenant={tenant_id} flow={flow_code} version={flow_version}")

    agents = _resolve_agents(session, tenant_id)
    try:
        validate_flow_graph(row["graph"], known_agents=set(agents), known_functions=RULE_NAMES,
                            known_conditions=CONDITION_NAMES)
    except FlowGraphError as exc:
        raise ConfigError(f"流程定义无效: {exc}") from exc

    snapshot = {
        "tenant_id": tenant_id, "flow_code": flow_code, "flow_version": row["version"],
        "graph": row["graph"], "agents": agents,
    }
    return snapshot
```

> 实现说明：`snapshot` 不含时间戳等易变字段，`snapshot_digest` 对同一快照稳定可复算；测试可再加一次 `build_snapshot` 断言两次 digest 相等。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_snapshot.py -q` → 全通过
```bash
git add backend/app/judgment_agent/core/snapshot.py backend/tests/test_snapshot.py
git commit -m "feat: 增加按租户的配置快照解析与冻结"
```

---

<!-- openspec-task: 2.1 -->
### Task 6: 可信根 Skill 解析与演示 Skill 文件

**Files:**
- Create: `backend/app/judgment_agent/skills/resolver.py`
- Create: `backend/app/judgment_agent/skills/judgment-demo/SKILL.md`
- Create: `backend/app/judgment_agent/skills/corn-analysis-demo/SKILL.md`
- Test: `backend/tests/test_skills_resolver.py`

**Interfaces:**
- Produces: `SkillError(ValueError)`、`trusted_skills_root() -> Path`、`resolve_skill(key: str, *, allowed: Iterable[str] | None = None, root: Path | None = None) -> Path`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_skills_resolver.py
import pytest

from judgment_agent.skills.resolver import SkillError, resolve_skill, trusted_skills_root


@pytest.mark.parametrize("key", ["judgment-demo", "corn-analysis-demo"])
def test_resolve_known_skill(key):
    path = resolve_skill(key, allowed={key})
    assert (path / "SKILL.md").is_file()
    assert path.is_relative_to(trusted_skills_root().resolve())


@pytest.mark.parametrize("key", ["/etc", "../skills", "a/b", "UPPER", "", "a_b"])
def test_reject_bad_key(key):
    with pytest.raises(SkillError):
        resolve_skill(key)


def test_reject_not_allowed():
    with pytest.raises(SkillError):
        resolve_skill("judgment-demo", allowed={"corn-analysis-demo"})


def test_reject_symlink_escape(tmp_path):
    root = tmp_path / "skills"
    outside = tmp_path / "outside"
    (root / "evil").mkdir(parents=True)
    outside.mkdir()
    (outside / "SKILL.md").write_text("x")
    (root / "evil" / "SKILL.md").symlink_to(outside / "SKILL.md")
    with pytest.raises(SkillError):
        resolve_skill("evil", root=root, allowed={"evil"})
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_skills_resolver.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

`skills/corn-analysis-demo/SKILL.md`：

```markdown
---
name: corn-analysis-demo
description: 玉米到港量变化的合成样例分析流程（C51）。
---
1. 先调用 indicator_query 查询指标编码 C51，核对 unit、as_of、source。
2. 把来源标为 SYNTHETIC 的数值仅视为合成样例，不得写成实时行情。
3. 输出 JSON：{"summary": "...", "indicators": {"C51": {"value": 2380, "unit": "元/吨"}}, "source": "SYNTHETIC"}。
```

`skills/judgment-demo/SKILL.md`：

```markdown
---
name: judgment-demo
description: 事件相关性判别规则：输出 related 与 confidence。
---
判断事件是否与玉米供应链相关，并给出 0-100 的置信度。
只输出 JSON：{"related": true, "confidence": 95, "reason": "一句理由"}。
```

```python
# backend/app/judgment_agent/skills/resolver.py
import re
from collections.abc import Iterable
from pathlib import Path

SKILL_KEY = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class SkillError(ValueError):
    pass


def trusted_skills_root() -> Path:
    return Path(__file__).resolve().parent


def resolve_skill(key: str, *, allowed: Iterable[str] | None = None,
                  root: Path | None = None) -> Path:
    if not isinstance(key, str) or not SKILL_KEY.fullmatch(key):
        raise SkillError(f"非法 Skill 目录键: {key!r}")
    if allowed is not None and key not in set(allowed):
        raise SkillError(f"未授权的 Skill 资源: {key}")
    base = (root or trusted_skills_root()).resolve()
    target = (base / key).resolve()
    if target == base or not target.is_relative_to(base):
        raise SkillError(f"Skill 路径越界: {key}")
    skill_md = target / "SKILL.md"
    if not skill_md.is_file() or not skill_md.read_text(encoding="utf-8").strip():
        raise SkillError(f"Skill 缺失: {key}")
    return target
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_skills_resolver.py -q` → 全通过
```bash
git add backend/app/judgment_agent/skills/resolver.py backend/app/judgment_agent/skills/judgment-demo/SKILL.md backend/app/judgment_agent/skills/corn-analysis-demo/SKILL.md backend/tests/test_skills_resolver.py
git commit -m "feat: 增加可信根 Skill 解析与演示 Skill"
```

---

<!-- openspec-task: 2.2 -->
### Task 7: 工具注册表与离线指标工具

**Files:**
- Create: `backend/app/judgment_agent/tools/indicator.py`
- Create: `backend/app/judgment_agent/tools/registry.py`
- Test: `backend/tests/test_tools_registry.py`

**Interfaces:**
- Consumes: `AppConfig`（Task 1）。
- Produces: `indicator_search(query: str) -> str`、`indicator_query(code: str) -> str`、`ToolBuildContext`、`TOOL_BUILDERS`、`ToolConfigError(ValueError)`、`build_tools(names, ctx) -> list[object]`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_tools_registry.py
import json

import pytest

from judgment_agent.core.config import AppConfig
from judgment_agent.tools.registry import ToolBuildContext, ToolConfigError, build_tools

CTX = ToolBuildContext(tenant_id="demo", user_id="ops", run_id="run-1", config=AppConfig())


def test_indicator_tools_are_offline_and_marked_synthetic():
    tools = build_tools(["indicator"], CTX)
    by_name = {t.__name__: t for t in tools}
    result = json.loads(by_name["indicator_query"]("C51"))
    assert result["value"] == 2380 and result["source"] == "SYNTHETIC"
    hits = json.loads(by_name["indicator_search"]("到港"))
    assert hits["source"] == "SYNTHETIC"


def test_unknown_tool_rejected():
    with pytest.raises(ToolConfigError):
        build_tools(["shell_exec"], CTX)


def test_calculator_limited_subset():
    tools = build_tools(["calculator"], CTX)
    assert len(tools) == 1  # CalculatorTools 实例，仅暴露 divide/multiply/subtract
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_tools_registry.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/tools/indicator.py
import json

INDICATOR_FIXTURES = {
    "C51": {"code": "C51", "name": "玉米到港量", "value": 2380, "unit": "元/吨",
            "change_pct": -12.0, "as_of": "2026-12-20", "source": "SYNTHETIC"},
}


def indicator_search(query: str) -> str:
    """按关键词检索可用指标（离线合成样例）。"""
    hits = [item for item in INDICATOR_FIXTURES.values()
            if query and (query in item["name"] or query.upper() in item["code"])]
    return json.dumps({"hits": hits, "source": "SYNTHETIC"}, ensure_ascii=False)


def indicator_query(code: str) -> str:
    """按指标编码查询合成指标值。"""
    item = INDICATOR_FIXTURES.get(code.upper())
    if item is None:
        return json.dumps({"error": "unknown_indicator", "code": code}, ensure_ascii=False)
    return json.dumps(item, ensure_ascii=False)
```

```python
# backend/app/judgment_agent/tools/registry.py
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from agno.tools.calculator import CalculatorTools

from judgment_agent.core.config import AppConfig
from judgment_agent.tools.indicator import indicator_query, indicator_search


class ToolConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ToolBuildContext:
    tenant_id: str
    user_id: str
    run_id: str
    config: AppConfig
    grants: frozenset[str] = field(default_factory=frozenset)
    extra: dict[str, Any] = field(default_factory=dict)


def _build_calculator(ctx: ToolBuildContext, params: dict) -> list[Any]:
    include = params.get("include") or ["divide", "multiply", "subtract"]
    allowed = {"add", "subtract", "multiply", "divide"}
    if not set(include) <= allowed:
        raise ToolConfigError(f"计算器工具越界: {include}")
    return [CalculatorTools(include_tools=list(include))]


def _build_indicator(ctx: ToolBuildContext, params: dict) -> list[Any]:
    return [indicator_search, indicator_query]


TOOL_BUILDERS: dict[str, Callable[[ToolBuildContext, dict], list[Any]]] = {
    "calculator": _build_calculator,
    "indicator": _build_indicator,
}


def build_tools(names: Iterable[str], ctx: ToolBuildContext) -> list[Any]:
    result: list[Any] = []
    for name in names:
        builder = TOOL_BUILDERS.get(name)
        if builder is None:
            raise ToolConfigError(f"未注册工具: {name}")
        result.extend(builder(ctx, {}))
    return result
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_tools_registry.py -q` → 全通过
```bash
git add backend/app/judgment_agent/tools/indicator.py backend/app/judgment_agent/tools/registry.py backend/tests/test_tools_registry.py
git commit -m "feat: 增加票据登记的工具注册表与离线指标工具"
```

---

<!-- openspec-task: 2.3 -->
### Task 8: 本地测试 MCP 服务与 Streamable HTTP 客户端

**Files:**
- Create: `demo/local_mcp_server/__init__.py`、`demo/local_mcp_server/server.py`、`demo/local_mcp_server/__main__.py`
- Create: `backend/app/judgment_agent/tools/mcp_client.py`
- Test: `backend/tests/test_mcp_client.py`

**Interfaces:**
- Consumes: `TOOL_NAMES_25`（Task 4 `seed_data.py`）。
- Produces: `McpError`、`McpTimeout`、`McpAuthError`、`McpBusinessError`、`McpClient(endpoint, token, timeout=60.0)`（`initialize()`、`list_tools() -> list[str]`、`call_tool(name, arguments) -> dict`、`close()`）、`demo.local_mcp_server.server.make_server(host="127.0.0.1", port=0, token=...)`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_mcp_client.py
import json
import threading

import pytest

from judgment_agent.tools.mcp_client import McpAuthError, McpClient, McpTimeout
from judgment_agent.core.seed_data import TOOL_NAMES_25
from demo.local_mcp_server.server import make_server

TOKEN = "test-local-mcp-token"


@pytest.fixture
def mcp_server():
    server = make_server(port=0, token=TOKEN)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://127.0.0.1:{port}/mcp"
    server.shutdown()
    server.server_close()


def test_initialize_and_list_25_tools(mcp_server):
    client = McpClient(endpoint=mcp_server, token=TOKEN, timeout=5.0)
    client.initialize()
    names = client.list_tools()
    assert names == list(TOOL_NAMES_25) and len(names) == 25
    out = client.call_tool("date_query", {})
    assert "2026-12-20" in json.dumps(out, ensure_ascii=False)
    client.close()


def test_bad_token_raises_auth_error(mcp_server):
    client = McpClient(endpoint=mcp_server, token="wrong-token", timeout=5.0)
    with pytest.raises(McpAuthError):
        client.initialize()
    client.close()


def test_timeout_classified(monkeypatch):
    def slow(*args, **kwargs):
        raise TimeoutError("slow")
    client = McpClient(endpoint="http://127.0.0.1:1/mcp", token=TOKEN, timeout=0.1)
    monkeypatch.setattr(client._client, "post", slow)
    with pytest.raises(McpTimeout):
        client.initialize()
    client.close()
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_mcp_client.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# demo/local_mcp_server/__init__.py
"""本地测试 MCP 服务（独立进程，仅回环地址）。"""
```

```python
# demo/local_mcp_server/server.py
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from judgment_agent.core.seed_data import TOOL_NAMES_25

TOOL_NAMES = TOOL_NAMES_25


def _result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def make_server(host="127.0.0.1", port=0, token=None):
    expected = token or os.environ.get("DEMO_LOCAL_MCP_TOKEN", "")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # 不打印请求头/令牌
            return

        def _send(self, status, body=None):
            raw = json.dumps(body).encode() if body is not None else b""
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            if raw:
                self.wfile.write(raw)

        def do_POST(self):
            if self.headers.get("Authorization") != f"Bearer {expected}":
                self._send(401, {"error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(length) or b"{}")
            method, rid = req.get("method"), req.get("id")
            if method == "initialize":
                self._send(200, _result(rid, {
                    "protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                    "serverInfo": {"name": "local-test-mcp", "version": "0.1.0"}}))
            elif method == "notifications/initialized":
                self._send(202, None)
            elif method == "tools/list":
                self._send(200, _result(rid, {"tools": [{"name": n} for n in TOOL_NAMES]}))
            elif method == "tools/call":
                params = req.get("params", {})
                name = params.get("name")
                if name not in TOOL_NAMES:
                    self._send(200, {"jsonrpc": "2.0", "id": rid,
                                     "error": {"code": -32602, "message": "unknown tool"}})
                    return
                value = {"date_query": "2026-12-20", "inventory_query": "inventory=1200"}.get(
                    name, f"{name}: synthetic ok")
                self._send(200, _result(rid, {"content": [{"type": "text", "text": str(value)}]}))
            else:
                self._send(200, {"jsonrpc": "2.0", "id": rid,
                                 "error": {"code": -32601, "message": "method not found"}})

    return ThreadingHTTPServer((host, port), Handler)
```

```python
# demo/local_mcp_server/__main__.py
from demo.local_mcp_server.server import make_server

if __name__ == "__main__":
    server = make_server(port=int(os.environ.get("DEMO_LOCAL_MCP_PORT", "18091")))
    server.serve_forever()
```

```python
# backend/app/judgment_agent/tools/mcp_client.py
import json

import httpx


class McpError(RuntimeError):
    pass


class McpTimeout(McpError):
    pass


class McpAuthError(McpError):
    pass


class McpBusinessError(McpError):
    pass


class McpClient:
    def __init__(self, endpoint: str, token: str, timeout: float = 60.0):
        self._endpoint = endpoint
        self._next_id = 0
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "Accept": "application/json, text/event-stream"},
        )

    def _call(self, method: str, params: dict | None, *, notification: bool = False):
        payload: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notification:
            self._next_id += 1
            payload["id"] = self._next_id
        try:
            response = self._client.post(self._endpoint, json=payload)
        except httpx.TimeoutException as exc:
            raise McpTimeout("MCP 调用超时") from exc
        except httpx.HTTPError as exc:
            raise McpBusinessError("MCP 请求失败") from exc
        if response.status_code in (401, 403):
            raise McpAuthError("MCP 认证失败")
        if notification:
            if response.status_code not in (200, 202, 204):
                raise McpBusinessError(f"MCP 通知失败: {response.status_code}")
            return None
        if response.status_code != 200:
            raise McpBusinessError(f"MCP 返回非预期状态: {response.status_code}")
        body = response.json()
        if "error" in body:
            raise McpBusinessError(f"MCP 业务错误: {body['error'].get('message', 'unknown')}")
        return body.get("result")

    def initialize(self) -> None:
        self._call("initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "judgment-agent", "version": "0.1.0"},
        })
        self._call("notifications/initialized", None, notification=True)

    def list_tools(self) -> list[str]:
        result = self._call("tools/list", {})
        return [tool["name"] for tool in result.get("tools", [])]

    def call_tool(self, name: str, arguments: dict) -> dict:
        result = self._call("tools/call", {"name": name, "arguments": arguments})
        text = json.dumps(result, ensure_ascii=False)
        return {"tool": name, "content": result.get("content", []), "text": text}

    def close(self) -> None:
        self._client.close()
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_mcp_client.py -q` → 全通过
```bash
git add demo/local_mcp_server backend/app/judgment_agent/tools/mcp_client.py backend/tests/test_mcp_client.py
git commit -m "feat: 增加本地测试 MCP 服务与 Streamable HTTP 客户端"
```

---

<!-- openspec-task: 2.4 -->
### Task 9: MCP 权限交集与调用前复核

**Files:**
- Create: `backend/app/judgment_agent/tools/authz.py`
- Test: `backend/tests/test_tools_authz.py`

**Interfaces:**
- Consumes: `TOOL_NAMES_25`（Task 4）。
- Produces: `PermissionDenied(PermissionError)`、`AuthzResult(allowed, missing_in_service, unauthorized_discovered)`、`intersect_tools(*, discovered, whitelist, agent_scope, tenant_grant, user_grant) -> AuthzResult`、`require_tool_allowed(tool_name: str, current_grants: Iterable[str]) -> None`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_tools_authz.py
import pytest

from judgment_agent.core.seed_data import MCP_WHITELIST_23, TOOL_NAMES_25
from judgment_agent.tools.authz import PermissionDenied, intersect_tools, require_tool_allowed


def test_intersection_reports_missing_and_unauthorized_separately():
    result = intersect_tools(
        discovered=set(TOOL_NAMES_25), whitelist=set(MCP_WHITELIST_23),
        agent_scope=set(MCP_WHITELIST_23), tenant_grant=set(MCP_WHITELIST_23),
        user_grant={"price_quote", "futures_main_contract", "futures_quote"},
    )
    assert result.unauthorized_discovered == frozenset({"market_order_execute", "raw_sql_query"})
    assert result.missing_in_service == frozenset()
    assert result.allowed == frozenset({"price_quote", "futures_main_contract", "futures_quote"})


def test_missing_in_service_reported():
    result = intersect_tools(
        discovered={"price_quote"}, whitelist={"price_quote", "inventory_query"},
        agent_scope={"price_quote", "inventory_query"}, tenant_grant={"price_quote", "inventory_query"},
        user_grant={"price_quote", "inventory_query"},
    )
    assert result.missing_in_service == frozenset({"inventory_query"})
    assert result.allowed == frozenset({"price_quote"})


def test_call_time_recheck_denies_revoked_tool():
    require_tool_allowed("inventory_query", {"inventory_query"})
    with pytest.raises(PermissionDenied):
        require_tool_allowed("inventory_query", set())
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_tools_authz.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/tools/authz.py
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
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_tools_authz.py -q` → 全通过
```bash
git add backend/app/judgment_agent/tools/authz.py backend/tests/test_tools_authz.py
git commit -m "feat: 增加 MCP 工具授权交集与调用前复核"
```

---

<!-- openspec-task: 2.5 -->
### Task 10: 模型工厂与离线 Agno 模型

**Files:**
- Create: `backend/app/judgment_agent/models/offline.py`
- Create: `backend/app/judgment_agent/models/registry.py`
- Test: `backend/tests/test_models_registry.py`

**Interfaces:**
- Consumes: `AppConfig`、`resolve_secret_ref`、`require_env`（Task 1）。
- Produces: `ModelConfigError(ValueError)`、`OfflineModel(role, outputs)`、`build_model(spec: dict, config: AppConfig) -> Model`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_models_registry.py
import pytest

from judgment_agent.core.config import AppConfig, FeatureFlags
from judgment_agent.models.offline import OfflineModel
from judgment_agent.models.registry import ModelConfigError, build_model

OFFLINE = {"provider": "offline", "model_id": "offline-mock", "credential_ref": None,
           "base_url_env": None, "params": {}, "authorized": True}
REAL = {"provider": "deepseek", "model_id": "deepseek-v4-pro-0813",
        "credential_ref": "env:DEEPSEEK_API_KEY", "base_url_env": "DEEPSEEK_BASE_URL",
        "params": {}, "authorized": True}


def test_offline_model_build():
    model = build_model(OFFLINE, AppConfig())
    assert isinstance(model, OfflineModel)


def test_real_model_needs_feature_flag(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://gateway.example.com")
    with pytest.raises(ModelConfigError):
        build_model(REAL, AppConfig(features=FeatureFlags(allow_real_model=False)))


def test_real_model_needs_authorized(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://gateway.example.com")
    spec = dict(REAL, authorized=False)
    with pytest.raises(ModelConfigError):
        build_model(spec, AppConfig(features=FeatureFlags(allow_real_model=True)))


def test_real_model_missing_env_rejected():
    with pytest.raises(Exception):
        build_model(REAL, AppConfig(features=FeatureFlags(allow_real_model=True)))
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_models_registry.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/models/offline.py
import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Iterator, List, Optional, Type, Union

from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse


@dataclass
class OfflineModel(Model):
    """离线 Agno 模型：不联网、不读密钥，按 role 返回预置 JSON。"""

    id: str = "offline-mock"
    provider: str = "offline"
    role: str = "generic"
    outputs: dict[str, str] = field(default_factory=dict)

    def _content(self, messages: List[Message]) -> str:
        if self.outputs:
            return self.outputs["default"] if "default" in self.outputs and len(self.outputs) == 1 \
                else json.dumps(self.outputs, ensure_ascii=False)
        return json.dumps({"role": self.role, "ok": True}, ensure_ascii=False)

    def invoke(self, messages: List[Message], assistant_message: Message,
               response_format: Optional[Union[dict, Type[Any]]] = None, tools=None,
               tool_choice=None, run_response=None, compress_tool_results: bool = False) -> ModelResponse:
        return ModelResponse(role="assistant", content=self._content(messages))

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse(content=response)

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._parse_provider_response(response)
```

```python
# backend/app/judgment_agent/models/registry.py
from agno.models.base import Model
from agno.models.deepseek import DeepSeek

from judgment_agent.core.config import AppConfig, resolve_secret_ref, require_env
from judgment_agent.models.offline import OfflineModel


class ModelConfigError(ValueError):
    pass


def build_model(spec: dict, config: AppConfig, *, role: str = "generic",
                outputs: dict[str, str] | None = None) -> Model:
    provider = spec.get("provider")
    if provider == "offline":
        return OfflineModel(id=spec.get("model_id", "offline-mock"), role=role,
                            outputs=outputs or {})
    if provider == "deepseek":
        if not config.features.allow_real_model:
            raise ModelConfigError("未开启真实模型开关 features.allow_real_model")
        if not spec.get("authorized"):
            raise ModelConfigError("模型未授权")
        base_url = require_env(spec.get("base_url_env") or "DEEPSEEK_BASE_URL")
        if not base_url.startswith("https://"):
            raise ModelConfigError("真实模型端点必须为 HTTPS")
        api_key = resolve_secret_ref(spec.get("credential_ref")) or ""
        if not api_key:
            raise ModelConfigError("缺少模型凭证")
        return DeepSeek(id=spec["model_id"], base_url=base_url, api_key=api_key,
                        timeout=60, max_retries=0)
    raise ModelConfigError(f"不支持的模型提供方: {provider!r}")
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_models_registry.py -q` → 全通过
```bash
git add backend/app/judgment_agent/models/offline.py backend/app/judgment_agent/models/registry.py backend/tests/test_models_registry.py
git commit -m "feat: 增加离线 Agno 模型与模型工厂"
```

---

<!-- openspec-task: 3.1 -->
### Task 11: 智能体装配工厂 agents/factory.py

**Files:**
- Create: `backend/app/judgment_agent/agents/factory.py`
- Modify: `backend/app/judgment_agent/tools/registry.py`（追加 `data-search-mcp`、`graph-http` 构建器）
- Test: `backend/tests/test_agents_factory.py`

**Interfaces:**
- Consumes: `resolve_skill`（Task 6）、`build_tools`/`TOOL_BUILDERS`（Task 7）、`build_model`（Task 10）、`McpClient`/`intersect_tools`（Task 8/9）。
- Produces: `build_agent(spec: dict, *, tenant_id, user_id, run_id, config, grants, role, outputs) -> Agent`、`describe_mounts(spec: dict) -> dict`、`build_capability_tools(capabilities: list[dict], ctx: ToolBuildContext) -> list[object]`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_agents_factory.py
import pytest
from agno.agent import Agent

from judgment_agent.agents.factory import build_agent, describe_mounts
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import seed_demo
from judgment_agent.core.snapshot import agent_spec, build_snapshot


@pytest.fixture
def snapshot(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        return build_snapshot(session, tenant_id="demo", flow_code="corn-judgment")


def test_build_agent_from_snapshot(snapshot):
    spec = agent_spec(snapshot, "data_analyst")
    agent = build_agent(spec, tenant_id="demo", user_id="ops", run_id="r1",
                        config=AppConfig(), grants=frozenset(), role="data_analyst",
                        outputs={"default": '{"summary": "ok"}'})
    assert isinstance(agent, Agent)


def test_unknown_skill_or_capability_rejected(snapshot):
    spec = dict(agent_spec(snapshot, "data_analyst"), skills=["../escape"])
    with pytest.raises(Exception):
        build_agent(spec, tenant_id="demo", user_id="ops", run_id="r1",
                    config=AppConfig(), grants=frozenset(), role="data_analyst", outputs={})
    spec2 = dict(agent_spec(snapshot, "data_analyst"),
                 capabilities=[{"code": "shell", "version": 1, "kind": "tool", "config": {}}])
    with pytest.raises(Exception):
        build_agent(spec2, tenant_id="demo", user_id="ops", run_id="r1",
                    config=AppConfig(), grants=frozenset(), role="data_analyst", outputs={})


def test_describe_mounts_lists_declared_resources(snapshot):
    mounts = describe_mounts(agent_spec(snapshot, "data_analyst"))
    assert mounts["skills"] == ["corn-analysis-demo"]
    assert [c["code"] for c in mounts["capabilities"]] == ["indicator", "data-search-mcp"]
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_agents_factory.py -q`
Expected: FAIL，`ModuleNotFoundError: judgment_agent.agents.factory`

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/agents/factory.py
import json
from typing import Any

from agno.agent import Agent
from agno.skills import LocalSkills, Skills

from judgment_agent.core.config import AppConfig
from judgment_agent.models.registry import build_model
from judgment_agent.skills.resolver import resolve_skill
from judgment_agent.tools.registry import TOOL_BUILDERS, ToolBuildContext, ToolConfigError


def describe_mounts(spec: dict) -> dict:
    return {
        "model": {"code": spec["model"]["code"], "version": spec["model"]["version"],
                  "provider": spec["model"]["provider"], "model_id": spec["model"]["model_id"]},
        "skills": list(spec.get("skills", [])),
        "capabilities": [{"code": c["code"], "version": c["version"]} for c in spec.get("capabilities", [])],
    }


def build_capability_tools(capabilities: list[dict], ctx: ToolBuildContext) -> list[Any]:
    tools: list[Any] = []
    for cap in capabilities:
        builder = TOOL_BUILDERS.get(cap["code"])
        if builder is None:
            raise ToolConfigError(f"未注册能力: {cap['code']}")
        tools.extend(builder(ctx, cap.get("config") or {}))
    return tools


def build_agent(
    spec: dict, *, tenant_id: str, user_id: str, run_id: str, config: AppConfig,
    grants: frozenset[str], role: str, outputs: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
) -> Agent:
    skills = [
        LocalSkills(str(resolve_skill(key, allowed=set(spec.get("skills", [])))))
        for key in spec.get("skills", [])
    ]
    tool_ctx = ToolBuildContext(
        tenant_id=tenant_id, user_id=user_id, run_id=run_id, config=config,
        grants=grants, extra={"agent_role": role, **(extra or {})},
    )
    tools = build_capability_tools(spec.get("capabilities", []), tool_ctx)
    model = build_model(spec["model"], config, role=role, outputs=outputs or {})
    return Agent(
        name=role,
        model=model,
        instructions=spec["instructions"],
        skills=Skills(loaders=skills) if skills else None,
        tools=tools or None,
        telemetry=False,
    )
```

`tools/registry.py` 追加两个构建器（在文件末尾注册）：

```python
# 追加到 backend/app/judgment_agent/tools/registry.py
def _build_graph_http(ctx: ToolBuildContext, params: dict) -> list[Any]:
    def graph_impact_path(event_id: str) -> str:
        """离线合成：返回从事件出发的影响路径。"""
        return json.dumps({"event_id": event_id, "path": ["玉米到港量", "C51", "现货价"],
                           "source": "SYNTHETIC"}, ensure_ascii=False)
    graph_impact_path.__name__ = "graph_impact_path"
    return [graph_impact_path]


def _build_data_search_mcp(ctx: ToolBuildContext, params: dict) -> list[Any]:
    from judgment_agent.tools.authz import intersect_tools, require_tool_allowed
    from judgment_agent.tools.mcp_client import McpClient
    from judgment_agent.core.config import require_env, resolve_secret_ref

    endpoint = require_env(params.get("endpoint_env", "DATA_SEARCH_MCP_ENDPOINT"))
    token = resolve_secret_ref(params.get("credential_ref", "env:DATA_SEARCH_MCP_TOKEN")) or ""
    client = McpClient(endpoint=endpoint, token=token,
                       timeout=float(params.get("timeout_seconds", 60)))
    client.initialize()
    discovered = client.list_tools()
    role = ctx.extra.get("agent_role", "")
    agent_scope = set(params.get("role_scopes", {}).get(role, []))
    result = intersect_tools(discovered=discovered, whitelist=params.get("whitelist", []),
                             agent_scope=agent_scope, tenant_grant=params.get("whitelist", []),
                             user_grant=ctx.grants)
    grant_provider = ctx.extra.get("grant_provider")

    def mcp_call(tool_name: str, arguments_json: str = "{}") -> str:
        """按已授权工具名调用 MCP；未授权在请求前拒绝。"""
        current = grant_provider() if callable(grant_provider) else result.allowed
        require_tool_allowed(tool_name, current)
        arguments = json.loads(arguments_json or "{}")
        return json.dumps(client.call_tool(tool_name, arguments), ensure_ascii=False)

    mcp_call.__name__ = "mcp_call"
    return [mcp_call]


TOOL_BUILDERS["graph-http"] = _build_graph_http
TOOL_BUILDERS["data-search-mcp"] = _build_data_search_mcp
```

> `tools/registry.py` 文件头需补 `import json`。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_agents_factory.py -q` → 全通过
```bash
git add backend/app/judgment_agent/agents/factory.py backend/app/judgment_agent/tools/registry.py backend/tests/test_agents_factory.py
git commit -m "feat: 增加按快照创建 Agno Agent 的装配工厂"
```

---

<!-- openspec-task: 3.2 -->
### Task 12: 节点输出契约与字段白名单校验

**Files:**
- Create: `backend/app/judgment_agent/validators/contracts.py`
- Create: `backend/app/judgment_agent/validators/mapping.py`
- Test: `backend/tests/test_validators.py`

**Interfaces:**
- Produces: `ContractError(ValueError)`、`validate_node_output(contract: str, raw: Any) -> dict`、`CONTRACTS`；`ALLOWED_ANALYSIS_FIELDS`、`FieldError(ValueError)`、`check_write_fields(fields: dict) -> None`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_validators.py
import pytest

from judgment_agent.validators.contracts import ContractError, validate_node_output
from judgment_agent.validators.mapping import FieldError, check_write_fields


def test_contract_accepts_json_string_and_normalizes_types():
    out = validate_node_output("classification", '{"related": true, "confidence": 95}')
    assert out == {"related": True, "confidence": 95}


@pytest.mark.parametrize("raw", [
    '{"related": "yes", "confidence": 95}',
    '{"related": true, "confidence": 101}',
    '{"related": true, "confidence": 95, "extra": 1}',
    "not json",
])
def test_contract_rejects_invalid(raw):
    with pytest.raises(ContractError):
        validate_node_output("classification", raw)


def test_write_fields_whitelist():
    check_write_fields({"topic_no": 1, "summary": "ok", "indicator_value": 2380})
    with pytest.raises(FieldError):
        check_write_fields({"topic_no": 1, "drop_table": "x"})
    with pytest.raises(FieldError):
        check_write_fields({"summary": 2380})
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_validators.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/validators/contracts.py
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ContractError(ValueError):
    pass


class ClassificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    related: bool
    confidence: int = Field(ge=0, le=100)


class InitialJudgeResult(ClassificationResult):
    reason: str = ""


class TopicSplitResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    topics: list[dict[str, Any]]


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: str
    fields: dict[str, str | int | float]
    evidence: list[str]


class CardResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Literal["pass", "revise"]
    reason: str = ""


CONTRACTS = {
    "classification": ClassificationResult,
    "initial_judge": InitialJudgeResult,
    "topic_split": TopicSplitResult,
    "analysis": AnalysisResult,
    "card_check": CardResult,
}


def validate_node_output(contract: str, raw: Any) -> dict:
    model = CONTRACTS.get(contract)
    if model is None:
        raise ContractError(f"未知输出契约: {contract}")
    value = raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ContractError(f"输出不是合法 JSON: {exc}") from exc
    try:
        return model.model_validate(value).model_dump()
    except ValidationError as exc:
        raise ContractError(f"输出不符合 {contract} 契约: {exc.errors()[0]['msg']}") from exc
```

```python
# backend/app/judgment_agent/validators/mapping.py
ALLOWED_ANALYSIS_FIELDS = frozenset({
    "topic_no", "analyst_id", "summary", "indicator_value", "indicator_unit", "source",
})
_ALLOWED_TYPES = (str, int, float)


class FieldError(ValueError):
    pass


def check_write_fields(fields: dict) -> None:
    if not isinstance(fields, dict) or not fields:
        raise FieldError("字段集不能为空")
    unknown = set(fields) - ALLOWED_ANALYSIS_FIELDS
    if unknown:
        raise FieldError(f"未授权字段: {sorted(unknown)}")
    for name, value in fields.items():
        if name == "topic_no":
            if not isinstance(value, int) or isinstance(value, bool):
                raise FieldError("topic_no 必须是整数")
        elif not isinstance(value, _ALLOWED_TYPES) or isinstance(value, bool):
            raise FieldError(f"{name} 类型非法")
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_validators.py -q` → 全通过
```bash
git add backend/app/judgment_agent/validators/contracts.py backend/app/judgment_agent/validators/mapping.py backend/tests/test_validators.py
git commit -m "feat: 增加节点输出契约与字段白名单校验"
```

---

<!-- openspec-task: 3.3 -->
### Task 13: 脱敏与运行事件

**Files:**
- Create: `backend/app/judgment_agent/observability/redact.py`
- Create: `backend/app/judgment_agent/observability/events.py`
- Test: `backend/tests/test_observability.py`

**Interfaces:**
- Consumes: `run_event` 表（Task 2）。
- Produces: `redact(value: Any, max_str: int = 32) -> Any`、`emit_event(session, *, run_id, node_id=None, unit_key=None, kind, payload=None, level="info", grant_provider=None) -> None`（`grant_provider` 不使用，仅保留签名兼容）。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_observability.py
from sqlalchemy import select

from judgment_agent.observability.events import emit_event
from judgment_agent.observability.redact import redact
from judgment_agent.core.tables import run_event


def test_redact_masks_secrets_and_truncates():
    payload = {
        "Authorization": "Bearer abcdef123456",
        "api_key": "sk-secret",
        "text": "x" * 100,
        "nested": {"token": "t0k", "ok": "fine"},
        "items": ["y" * 60],
    }
    out = redact(payload)
    assert out["Authorization"] == "[REDACTED]" and out["api_key"] == "[REDACTED]"
    assert out["text"] == "x" * 32 + "…(len=100)"
    assert out["nested"]["token"] == "[REDACTED]" and out["nested"]["ok"] == "fine"
    assert out["items"][0].endswith("…(len=60)")


def test_emit_event_persists_redacted_payload(db):
    with db.session_factory() as session:
        emit_event(session, run_id="run-1", node_id="classify", kind="model_call",
                   payload={"Authorization": "Bearer zzz", "model": "offline-mock"})
        session.commit()
        row = session.execute(select(run_event).where(run_event.c.run_id == "run-1")).mappings().one()
    assert row["payload"]["Authorization"] == "[REDACTED]"
    assert row["payload"]["model"] == "offline-mock"
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_observability.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/observability/redact.py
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
```

```python
# backend/app/judgment_agent/observability/events.py
from sqlalchemy import insert
from sqlalchemy.orm import Session

from judgment_agent.core.tables import run_event
from judgment_agent.observability.redact import redact


def emit_event(
    session: Session, *, run_id: str, kind: str, node_id: str | None = None,
    unit_key: str | None = None, payload: dict | None = None, level: str = "info",
    grant_provider=None,
) -> None:
    session.execute(insert(run_event).values(
        run_id=run_id, node_id=node_id, unit_key=unit_key, kind=kind, level=level,
        payload=redact(payload or {}),
    ))
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_observability.py -q` → 全通过（有 DB 时 2 passed）
```bash
git add backend/app/judgment_agent/observability/redact.py backend/app/judgment_agent/observability/events.py backend/tests/test_observability.py
git commit -m "feat: 增加脱敏与 run_event 事件记录"
```

---

<!-- openspec-task: 4.1 -->
### Task 14: 独立业务服务骨架、鉴权与只读接口

**Files:**
- Create: `demo/business_service/__init__.py`
- Create: `demo/business_service/store.py`
- Create: `demo/business_service/auth.py`
- Create: `demo/business_service/app.py`
- Test: `backend/tests/test_business_service_read.py`

**Interfaces:**
- Produces: `make_engine(dsn) -> Engine`、`init_db(engine) -> None`、`seed_business(engine) -> None`、`resolve_actor(authorization: str | None) -> Actor`、`create_app(engine: Engine | None = None) -> FastAPI`；接口 `GET /demo/events/{id}`、`GET /demo/tasks/{id}/inputs`、`GET /demo/events/{id}/baseline`、`GET /demo/tasks/{id}/form`、`POST /demo/tasks`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_business_service_read.py
import importlib
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from demo.business_service.app import create_app
from demo.business_service.store import init_db, seed_business

SCHEMA = "mock_business"


@pytest.fixture
def client(monkeypatch):
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    engine = create_engine(dsn)
    init_db(engine)
    seed_business(engine)
    monkeypatch.setenv("DEMO_BUSINESS_TOKENS",
                       '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')
    with TestClient(create_app(engine)) as c:
        yield c
    engine.dispose()


H = {"Authorization": "Bearer tok-demo"}


def test_read_event_and_unknown_event(client):
    r = client.get("/demo/events/EVT-CORN-001", headers=H)
    assert r.status_code == 200 and r.json()["variety"] == "玉米"
    assert client.get("/demo/events/NOPE", headers=H).status_code == 404


def test_unauthorized_tenant_rejected(client):
    assert client.get("/demo/events/EVT-CORN-001").status_code == 401
    assert client.get("/demo/events/EVT-CORN-001", headers={"Authorization": "Bearer tok-other"}).status_code == 401


def test_baseline_preview_and_form_groups(client):
    preview = client.get("/demo/events/EVT-CORN-001/baseline", headers=H)
    assert preview.status_code == 200 and preview.json()["split_limit"] > 0
    task = client.post("/demo/tasks", headers=H, json={"event_id": "EVT-CORN-001", "business_version": "v1"})
    task_id = task.json()["task_id"]
    again = client.post("/demo/tasks", headers=H, json={"event_id": "EVT-CORN-001", "business_version": "v1"})
    assert again.json()["task_id"] == task_id
    form = client.get(f"/demo/tasks/{task_id}/form", headers=H).json()
    assert set(form["groups"]) == {"event", "snapshot", "task", "topics", "analyst_plan",
                                   "analyst_results", "dispatch_log", "evaluation"}
    assert isinstance(form["groups"]["evaluation"], list)
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_business_service_read.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# demo/business_service/store.py
import json

from sqlalchemy import (
    Column, DateTime, Integer, MetaData, Table, Text, UniqueConstraint, create_engine, insert, select, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

SCHEMA = "mock_business"
metadata = MetaData(schema=SCHEMA)

event = Table("event", metadata,
    Column("tenant_id", Text, primary_key=True), Column("event_id", Text, primary_key=True),
    Column("title", Text, nullable=False), Column("variety", Text, nullable=False),
    Column("category", Text, nullable=False), Column("description", Text, nullable=False),
    Column("version", Text, nullable=False),
)
baseline = Table("baseline", metadata,
    Column("tenant_id", Text, primary_key=True), Column("event_id", Text, primary_key=True),
    Column("business_version", Text, primary_key=True),
    Column("snapshot_cutoff", Text, nullable=False), Column("indicators", JSONB, nullable=False),
    Column("split_limit", Integer, nullable=False),
)
task = Table("task", metadata,
    Column("task_id", Text, primary_key=True), Column("tenant_id", Text, nullable=False),
    Column("event_id", Text, nullable=False), Column("business_version", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("tenant_id", "event_id", "business_version"),
)
task_form = Table("task_form", metadata,
    Column("task_id", Text, primary_key=True), Column("tenant_id", Text, nullable=False),
    Column("business_version", Text, nullable=False),
    Column("form", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
)
write_receipt = Table("write_receipt", metadata,
    Column("idempotency_key", Text, primary_key=True),
    Column("tenant_id", Text, nullable=False), Column("request_hash", Text, nullable=False),
    Column("response", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

FORM_GROUPS = ("event", "snapshot", "task", "topics", "analyst_plan", "analyst_results",
               "dispatch_log", "evaluation")


def init_db(engine) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
        metadata.create_all(conn, checkfirst=True)


def seed_business(engine) -> None:
    with engine.begin() as conn:
        conn.execute(insert(event).values(
            tenant_id="demo", event_id="EVT-CORN-001", title="玉米到港量减少",
            variety="玉米", category="供给", description="到港量环比 -12%", version="v1",
        ).on_conflict_do_nothing())
        conn.execute(insert(baseline).values(
            tenant_id="demo", event_id="EVT-CORN-001", business_version="v1",
            snapshot_cutoff="2026-12-20T00:00:00Z",
            indicators=[{"code": "C51", "name": "玉米到港量"}], split_limit=3,
        ).on_conflict_do_nothing())


def ensure_task(session: Session, *, tenant_id: str, event_id: str, business_version: str) -> dict:
    existing = session.execute(select(task).where(
        task.c.tenant_id == tenant_id, task.c.event_id == event_id,
        task.c.business_version == business_version)).mappings().first()
    if existing:
        return {"task_id": existing["task_id"], "business_version": business_version}
    task_id = f"TASK-{event_id}-{business_version}"
    session.execute(insert(task).values(
        task_id=task_id, tenant_id=tenant_id, event_id=event_id, business_version=business_version))
    return {"task_id": task_id, "business_version": business_version}
```

```python
# demo/business_service/auth.py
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
    raw = os.environ.get("DEMO_BUSINESS_TOKENS", "{}")
    tokens = json.loads(raw)
    record = tokens.get(token)
    if record is None:
        raise AuthError("令牌无效")
    return Actor(tenant_id=record["tenant_id"], user_id=record["user_id"],
                 roles=frozenset(record.get("roles", [])))
```

```python
# demo/business_service/app.py
import os
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from demo.business_service.auth import Actor, AuthError, resolve_actor
from demo.business_service.store import (
    FORM_GROUPS, baseline, ensure_task as store_ensure_task, event, init_db, task, task_form,
)


def make_engine() -> Engine:
    dsn = os.environ.get("JUDGMENT_BUSINESS_DSN")
    if not dsn:
        raise RuntimeError("缺少 JUDGMENT_BUSINESS_DSN")
    return create_engine(dsn)


def _actor(authorization: str | None = Header(default=None)) -> Actor:
    try:
        return resolve_actor(authorization)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail={"error": "unauthorized"}) from exc


def create_app(engine: Engine | None = None) -> FastAPI:
    app = FastAPI(title="demo-business-service")
    state: dict[str, Engine | None] = {"engine": engine}

    def get_engine() -> Engine:
        if state["engine"] is None:
            state["engine"] = make_engine()
        return state["engine"]

    def session() -> Session:
        return Session(get_engine())

    @app.get("/demo/events/{event_id}")
    def read_event(event_id: str, actor: Actor = Depends(_actor)):
        with session() as s:
            row = s.execute(select(event).where(
                event.c.tenant_id == actor.tenant_id, event.c.event_id == event_id)).mappings().first()
        if row is None:
            raise HTTPException(status_code=404, detail={"error": "event_not_found"})
        return {k: row[k] for k in ("event_id", "title", "variety", "category", "description", "version")}

    @app.get("/demo/events/{event_id}/baseline")
    def read_baseline_preview(event_id: str, business_version: str = "v1",
                              actor: Actor = Depends(_actor)):
        with session() as s:
            row = s.execute(select(baseline).where(
                baseline.c.tenant_id == actor.tenant_id, baseline.c.event_id == event_id,
                baseline.c.business_version == business_version)).mappings().first()
        if row is None:
            raise HTTPException(status_code=404, detail={"error": "baseline_not_found"})
        return {"event_id": event_id, "snapshot_cutoff": row["snapshot_cutoff"],
                "indicators": row["indicators"], "split_limit": row["split_limit"],
                "business_version": business_version, "persisted": False}

    @app.get("/demo/tasks/{task_id}/inputs")
    def read_baseline(task_id: str, actor: Actor = Depends(_actor)):
        with session() as s:
            t = s.execute(select(task).where(
                task.c.task_id == task_id, task.c.tenant_id == actor.tenant_id)).mappings().first()
            if t is None:
                raise HTTPException(status_code=404, detail={"error": "task_not_found"})
            b = s.execute(select(baseline).where(
                baseline.c.tenant_id == actor.tenant_id, baseline.c.event_id == t["event_id"],
                baseline.c.business_version == t["business_version"])).mappings().first()
        if b is None:
            raise HTTPException(status_code=404, detail={"error": "baseline_not_found"})
        return {"task_id": task_id, "snapshot_cutoff": b["snapshot_cutoff"],
                "indicators": b["indicators"], "split_limit": b["split_limit"],
                "business_version": t["business_version"]}

    @app.post("/demo/tasks")
    def create_or_get_task(body: dict, actor: Actor = Depends(_actor)):
        event_id = body.get("event_id")
        business_version = body.get("business_version")
        if not event_id or not business_version:
            raise HTTPException(status_code=422, detail={"error": "invalid_request"})
        with session() as s:
            ev = s.execute(select(event).where(
                event.c.tenant_id == actor.tenant_id, event.c.event_id == event_id)).first()
            if ev is None:
                raise HTTPException(status_code=404, detail={"error": "event_not_found"})
            result = store_ensure_task(s, tenant_id=actor.tenant_id, event_id=event_id,
                                       business_version=business_version)
            s.commit()
        return result

    @app.get("/demo/tasks/{task_id}/form")
    def read_form(task_id: str, actor: Actor = Depends(_actor)):
        with session() as s:
            t = s.execute(select(task).where(
                task.c.task_id == task_id, task.c.tenant_id == actor.tenant_id)).mappings().first()
            form = s.execute(select(task_form).where(task_form.c.task_id == task_id)).mappings().first()
        if t is None:
            raise HTTPException(status_code=404, detail={"error": "task_not_found"})
        stored = dict(form["form"]) if form else {}
        groups = {name: stored.get(name, [] if name == "evaluation" else {}) for name in FORM_GROUPS}
        groups["task"] = groups["task"] or {"task_id": task_id, "business_version": t["business_version"]}
        return {"task_id": task_id, "business_version": t["business_version"], "groups": groups}
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_business_service_read.py -q`（有隔离库时）→ 全通过
```bash
git add demo/business_service backend/tests/test_business_service_read.py
git commit -m "feat: 增加独立演示业务服务的只读接口与幂等建任务"
```

---

<!-- openspec-task: 4.2 -->
### Task 15: WRITE_ANALYSIS 幂等回执与冲突处理

**Files:**
- Modify: `demo/business_service/store.py`（增加 `write_analysis`）
- Modify: `demo/business_service/app.py`（增加 `POST /demo/field-updates`）
- Test: `backend/tests/test_business_service_write.py`

**Interfaces:**
- Consumes: Task 14 的 store / app / auth。
- Produces: `store.write_analysis(session, *, tenant_id, task_id, business_version, unit_key, fields, idempotency_key) -> tuple[int, dict]`、HTTP `POST /demo/field-updates`（200 原回执 / 409 冲突 / 422 字段非法 / 404 任务不存在）。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_business_service_write.py
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from demo.business_service.app import create_app
from demo.business_service.store import init_db, seed_business, task_form

H = {"Authorization": "Bearer tok-demo"}


@pytest.fixture
def client(monkeypatch):
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    engine = create_engine(dsn)
    init_db(engine)
    seed_business(engine)
    monkeypatch.setenv("DEMO_BUSINESS_TOKENS",
                       '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c
    engine.dispose()


def _setup_task(client):
    return client.post("/demo/tasks", headers=H,
                       json={"event_id": "EVT-CORN-001", "business_version": "v1"}).json()["task_id"]


def _body(task_id, key="k1", fields=None):
    return {"task_id": task_id, "business_version": "v1", "unit_key": "v1:1:data_1",
            "idempotency_key": key,
            "fields": fields or {"topic_no": 1, "summary": "到港量下降", "indicator_value": 2380}}


def test_same_key_same_value_returns_original_receipt(client):
    task_id = _setup_task(client)
    first = client.post("/demo/field-updates", headers=H, json=_body(task_id))
    second = client.post("/demo/field-updates", headers=H, json=_body(task_id))
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["receipt_id"] == second.json()["receipt_id"]
    with client.engine.connect() as conn:
        count = conn.execute(select(func.count()).select_from(task_form)).scalar_one()
    assert count == 1


def test_same_key_different_value_conflicts(client):
    task_id = _setup_task(client)
    assert client.post("/demo/field-updates", headers=H, json=_body(task_id)).status_code == 200
    conflict = client.post("/demo/field-updates", headers=H,
                           json=_body(task_id, fields={"topic_no": 1, "summary": "别的值"}))
    assert conflict.status_code == 409


def test_invalid_field_rejects_whole_request(client):
    task_id = _setup_task(client)
    bad = client.post("/demo/field-updates", headers=H,
                      json=_body(task_id, fields={"topic_no": 1, "drop_table": "x"}))
    assert bad.status_code == 422
    good = client.post("/demo/field-updates", headers=H, json=_body(task_id))
    assert good.status_code == 200  # 整次拒绝，未占用幂等键
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_business_service_write.py -q`
Expected: FAIL（404 Not Found on POST /demo/field-updates）

- [ ] **Step 3: 实现**

```python
# 追加到 demo/business_service/store.py
import hashlib
from judgment_agent.validators.mapping import FieldError, check_write_fields

FIELDS_VERIFIER = check_write_fields  # 与基座共用同一白名单实现


def _request_hash(task_id: str, business_version: str, unit_key: str, fields: dict) -> str:
    raw = json.dumps({"task_id": task_id, "business_version": business_version,
                      "unit_key": unit_key, "fields": fields}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class VersionConflict(ValueError):
    pass


class IdempotencyConflict(ValueError):
    pass


def write_analysis(session: Session, *, tenant_id: str, task_id: str, business_version: str,
                   unit_key: str, fields: dict, idempotency_key: str) -> tuple[int, dict]:
    FIELDS_VERIFIER(fields)
    t = session.execute(select(task).where(
        task.c.task_id == task_id, task.c.tenant_id == tenant_id)).mappings().first()
    if t is None:
        return 404, {"error": "task_not_found"}
    if t["business_version"] != business_version:
        raise VersionConflict("业务版本已过期")
    request_hash = _request_hash(task_id, business_version, unit_key, fields)
    receipt = session.execute(select(write_receipt).where(
        write_receipt.c.idempotency_key == idempotency_key).with_for_update()).mappings().first()
    if receipt is not None:
        if receipt["request_hash"] != request_hash:
            raise IdempotencyConflict("同键异值")
        return 200, receipt["response"]
    response = {
        "receipt_id": idempotency_key, "task_id": task_id, "business_version": business_version,
        "unit_key": unit_key, "fields": fields,
        "written_at": datetime.now(timezone.utc).isoformat(),
    }
    session.execute(insert(write_receipt).values(
        idempotency_key=idempotency_key, tenant_id=tenant_id, request_hash=request_hash,
        response=response))
    form_row = session.execute(select(task_form).where(task_form.c.task_id == task_id)).mappings().first()
    form = dict(form_row["form"]) if form_row else {}
    results = dict(form.get("analyst_results", {}))
    results[unit_key] = fields
    form["analyst_results"] = results
    form["dispatch_log"] = list(form.get("dispatch_log", [])) + [{"unit_key": unit_key, "receipt": idempotency_key}]
    if form_row is None:
        session.execute(insert(task_form).values(task_id=task_id, tenant_id=tenant_id,
                                                  business_version=business_version, form=form))
    else:
        session.execute(task_form.update().where(task_form.c.task_id == task_id).values(form=form))
    return 200, response
```

```python
# 追加到 demo/business_service/app.py 的 create_app 内
from demo.business_service.store import IdempotencyConflict, VersionConflict, write_analysis
from judgment_agent.validators.mapping import FieldError

    @app.post("/demo/field-updates")
    def field_updates(body: dict, actor: Actor = Depends(_actor)):
        required = ("task_id", "business_version", "unit_key", "idempotency_key", "fields")
        if any(not body.get(key) for key in required):
            raise HTTPException(status_code=422, detail={"error": "invalid_request"})
        try:
            with session() as s:
                status, payload = write_analysis(
                    s, tenant_id=actor.tenant_id, task_id=body["task_id"],
                    business_version=body["business_version"], unit_key=body["unit_key"],
                    fields=body["fields"], idempotency_key=body["idempotency_key"])
                if status == 200:
                    s.commit()
        except FieldError as exc:
            raise HTTPException(status_code=422, detail={"error": "invalid_field", "detail": str(exc)}) from exc
        except VersionConflict as exc:
            raise HTTPException(status_code=409, detail={"error": "version_conflict"}) from exc
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail={"error": "idempotency_conflict"}) from exc
        if status != 200:
            raise HTTPException(status_code=status, detail=payload)
        return payload
```

> 说明：`store.py` 顶部需补 `from sqlalchemy import update`（或直接用现有 `insert`/`select` 与 `task_form.update()` 已含在 sqlalchemy 导入中）以及 `from datetime import datetime, timezone`。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_business_service_write.py -q`（有隔离库时）→ 全通过
```bash
git add demo/business_service/store.py demo/business_service/app.py backend/tests/test_business_service_write.py
git commit -m "feat: 增加 WRITE_ANALYSIS 事务幂等回执与冲突处理"
```

---

<!-- openspec-task: 4.3 -->
### Task 16: 基座业务 HTTP 适配与独立回读

**Files:**
- Create: `backend/app/judgment_agent/tools/business_http.py`
- Test: `backend/tests/test_business_http.py`

**Interfaces:**
- Consumes: `check_write_fields`（Task 12）、`business_service.app:create_app`（Task 14/15）。
- Produces: `BusinessHttpClient(base_url: str, token: str, timeout: float = 5.0)`，方法 `read_event(event_id)`、`read_baseline(*, task_id, event_id, business_version)`、`read_baseline_preview(event_id, business_version="v1")`、`create_task(*, event_id, business_version)`、`write_analysis(*, task_id, business_version, unit_key, fields, idempotency_key)`、`read_form(task_id, *, business_version)`、`verify_write(*, task_id, business_version, unit_key, expected_fields)`；属性 `write_requests: int`（只计写请求）；异常 `BusinessHttpError(RuntimeError)`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_business_http.py
import os
import socket
import threading
import time

import pytest
import uvicorn
from sqlalchemy import create_engine

from demo.business_service.app import create_app
from demo.business_service.store import init_db, seed_business
from judgment_agent.tools.business_http import BusinessHttpClient, BusinessHttpError


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def business(monkeypatch):
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    engine = create_engine(dsn)
    init_db(engine)
    seed_business(engine)
    monkeypatch.setenv("DEMO_BUSINESS_TOKENS",
                       '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')
    port = _free_port()
    config = uvicorn.Config(create_app(engine), host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)
    engine.dispose()


def test_write_then_independent_readback(business):
    client = BusinessHttpClient(business, "tok-demo")
    task = client.create_task(event_id="EVT-CORN-001", business_version="v1")
    fields = {"topic_no": 1, "summary": "到港量下降", "indicator_value": 2380}
    receipt = client.write_analysis(task_id=task["task_id"], business_version="v1",
                                    unit_key="v1:1:data_1", fields=fields,
                                    idempotency_key="idem-1")
    assert receipt["receipt_id"] == "idem-1" and client.write_requests == 1
    assert client.verify_write(task_id=task["task_id"], business_version="v1",
                               unit_key="v1:1:data_1", expected_fields=fields) is True
    wrong = dict(fields, summary="不一致")
    assert client.verify_write(task_id=task["task_id"], business_version="v1",
                               unit_key="v1:1:data_1", expected_fields=wrong) is False


def test_invalid_fields_rejected_before_http(business):
    client = BusinessHttpClient(business, "tok-demo")
    task = client.create_task(event_id="EVT-CORN-001", business_version="v1")
    with pytest.raises(BusinessHttpError):
        client.write_analysis(task_id=task["task_id"], business_version="v1",
                              unit_key="v1:1:data_1", fields={"drop_table": "x"},
                              idempotency_key="idem-2")
    assert client.write_requests == 0


def test_unknown_event_classified_error(business):
    client = BusinessHttpClient(business, "tok-demo")
    with pytest.raises(BusinessHttpError):
        client.read_event("NOPE")
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_business_http.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/tools/business_http.py
import json

import httpx

from judgment_agent.validators.mapping import FieldError, check_write_fields


class BusinessHttpError(RuntimeError):
    pass


class BusinessHttpClient:
    def __init__(self, base_url: str, token: str, timeout: float = 5.0):
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=httpx.Timeout(timeout),
                                    headers={"Authorization": f"Bearer {token}"})
        self.write_requests = 0

    def _request(self, method: str, path: str, *, json_body: dict | None = None,
                 write: bool = False) -> dict:
        if write:
            self.write_requests += 1
        try:
            response = self._client.request(method, path, json=json_body)
        except httpx.TimeoutException as exc:
            raise BusinessHttpError("业务服务超时") from exc
        except httpx.HTTPError as exc:
            raise BusinessHttpError("业务服务不可用") from exc
        if response.status_code >= 400:
            raise BusinessHttpError(f"业务服务错误 {response.status_code}: {response.text[:120]}")
        return response.json()

    def read_event(self, event_id: str) -> dict:
        return self._request("GET", f"/demo/events/{event_id}")

    def read_baseline_preview(self, event_id: str, business_version: str = "v1") -> dict:
        return self._request("GET", f"/demo/events/{event_id}/baseline?business_version={business_version}")

    def read_baseline(self, *, task_id: str, event_id: str, business_version: str) -> dict:
        if not task_id or task_id.startswith("dry-"):
            return self.read_baseline_preview(event_id, business_version)
        return self._request("GET", f"/demo/tasks/{task_id}/inputs")

    def create_task(self, *, event_id: str, business_version: str) -> dict:
        return self._request("POST", "/demo/tasks", write=True,
                             json_body={"event_id": event_id, "business_version": business_version})

    def write_analysis(self, *, task_id: str, business_version: str, unit_key: str,
                       fields: dict, idempotency_key: str) -> dict:
        try:
            check_write_fields(fields)
        except FieldError as exc:
            raise BusinessHttpError(f"字段校验失败: {exc}") from exc
        return self._request("POST", "/demo/field-updates", write=True, json_body={
            "task_id": task_id, "business_version": business_version, "unit_key": unit_key,
            "fields": fields, "idempotency_key": idempotency_key})

    def read_form(self, task_id: str, *, business_version: str) -> dict:
        return self._request("GET", f"/demo/tasks/{task_id}/form")

    def verify_write(self, *, task_id: str, business_version: str, unit_key: str,
                     expected_fields: dict) -> bool:
        form = self.read_form(task_id, business_version=business_version)
        results = form.get("groups", {}).get("analyst_results", {})
        return results.get(unit_key) == expected_fields
```

> 实现说明：`read_baseline_preview` 直接写成 `return self._request("GET", f"/demo/events/{event_id}/baseline?business_version={business_version}")`，删除上面冗余的条件写法。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_business_http.py -q`（有隔离库时）→ 全通过
```bash
git add backend/app/judgment_agent/tools/business_http.py backend/tests/test_business_http.py
git commit -m "feat: 增加业务 HTTP 适配与独立回读核对"
```

---

<!-- openspec-task: 4.4 -->
### Task 17: dry-run 拟写状态 runtime/dryrun.py

**Files:**
- Create: `backend/app/judgment_agent/runtime/dryrun.py`
- Test: `backend/tests/test_dryrun.py`

**Interfaces:**
- Consumes: `dry_draft` 表（Task 2）、`BusinessHttpClient`（Task 16）。
- Produces: `WriteSink` 协议（`read_event`/`read_baseline`/`create_task`/`write_analysis`/`read_form`）、`DryRunSink(inner, db, tenant_id, run_id)`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_dryrun.py
from judgment_agent.runtime.dryrun import DryRunSink


class FakeBusiness:
    write_requests = 0

    def read_event(self, event_id):
        return {"event_id": event_id, "title": "玉米到港量减少"}

    def read_baseline(self, *, task_id, event_id, business_version):
        return {"event_id": event_id, "split_limit": 3, "indicators": [{"code": "C51"}]}

    def read_form(self, task_id, *, business_version):
        raise AssertionError("dry-run 不应读取未建任务表单")

    def create_task(self, **kwargs):
        raise AssertionError("dry-run 不得调用业务写")

    def write_analysis(self, **kwargs):
        raise AssertionError("dry-run 不得调用业务写")


def test_dryrun_no_business_writes_and_isolated(db):
    inner = FakeBusiness()
    sink = DryRunSink(inner, db, tenant_id="demo", run_id="run-a")
    task = sink.create_task(event_id="EVT-CORN-001", business_version="v1")
    assert task["persisted"] is False and task["task_id"].startswith("dry-run-a-")
    sink.write_analysis(task_id=task["task_id"], business_version="v1", unit_key="v1:1:data_1",
                        fields={"topic_no": 1, "summary": "ok"}, idempotency_key="k-1")
    form = sink.read_form(task["task_id"], business_version="v1")
    assert form["groups"]["analyst_results"]["v1:1:data_1"]["summary"] == "ok"
    assert form["persisted"] is False
    other = DryRunSink(inner, db, tenant_id="demo", run_id="run-b")
    assert other.read_form(task["task_id"], business_version="v1")["groups"]["analyst_results"] == {}
    assert inner.write_requests == 0
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_dryrun.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/runtime/dryrun.py
from typing import Any, Protocol

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from judgment_agent.core.db import Db
from judgment_agent.core.tables import dry_draft
from judgment_agent.validators.mapping import check_write_fields


class WriteSink(Protocol):
    def read_event(self, event_id: str) -> dict: ...
    def read_baseline(self, *, task_id: str, event_id: str, business_version: str) -> dict: ...
    def create_task(self, *, event_id: str, business_version: str) -> dict: ...
    def write_analysis(self, *, task_id: str, business_version: str, unit_key: str,
                       fields: dict, idempotency_key: str) -> dict: ...
    def read_form(self, task_id: str, *, business_version: str) -> dict: ...


class DryRunSink:
    def __init__(self, inner: Any, db: Db, *, tenant_id: str, run_id: str):
        self._inner = inner
        self._db = db
        self._tenant_id = tenant_id
        self._run_id = run_id

    def _put(self, session, draft_key: str, payload: dict) -> None:
        session.execute(pg_insert(dry_draft).values(
            tenant_id=self._tenant_id, run_id=self._run_id, draft_key=draft_key, payload=payload,
        ).on_conflict_do_update(index_elements=["tenant_id", "run_id", "draft_key"],
                                set_={"payload": payload}))

    def _drafts(self, session) -> dict[str, dict]:
        rows = session.execute(select(dry_draft).where(
            dry_draft.c.tenant_id == self._tenant_id, dry_draft.c.run_id == self._run_id)).mappings().all()
        return {r["draft_key"]: r["payload"] for r in rows}

    def read_event(self, event_id: str) -> dict:
        return self._inner.read_event(event_id)

    def read_baseline(self, *, task_id: str, event_id: str, business_version: str) -> dict:
        return self._inner.read_baseline(task_id="", event_id=event_id, business_version=business_version)

    def create_task(self, *, event_id: str, business_version: str) -> dict:
        draft_task = f"dry-{self._run_id}-{event_id}"
        with self._db.session_factory() as session:
            self._put(session, f"task:{event_id}:{business_version}",
                      {"task_id": draft_task, "business_version": business_version})
            session.commit()
        return {"task_id": draft_task, "business_version": business_version, "persisted": False}

    def write_analysis(self, *, task_id: str, business_version: str, unit_key: str,
                       fields: dict, idempotency_key: str) -> dict:
        check_write_fields(fields)
        with self._db.session_factory() as session:
            self._put(session, f"unit:{unit_key}", {"fields": fields, "idempotency_key": idempotency_key})
            session.commit()
        return {"receipt_id": f"dry-{idempotency_key}", "task_id": task_id, "unit_key": unit_key,
                "fields": fields, "persisted": False}

    def read_form(self, task_id: str, *, business_version: str) -> dict:
        with self._db.session_factory() as session:
            drafts = self._drafts(session)
        results = {key.removeprefix("unit:"): value["fields"]
                   for key, value in drafts.items() if key.startswith("unit:")}
        groups = {"event": {}, "snapshot": {}, "task": {"task_id": task_id, "persisted": False},
                  "topics": {}, "analyst_plan": {}, "analyst_results": results,
                  "dispatch_log": [], "evaluation": []}
        return {"task_id": task_id, "business_version": business_version, "groups": groups,
                "persisted": False}
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_dryrun.py -q`（有隔离库时）→ 通过
```bash
git add backend/app/judgment_agent/runtime/dryrun.py backend/tests/test_dryrun.py
git commit -m "feat: 增加试运行隔离拟写状态"
```

---

<!-- openspec-task: 5.1 -->
### Task 18: 注册条件与确定性规则 workflows/

**Files:**
- Create: `backend/app/judgment_agent/workflows/conditions.py`
- Create: `backend/app/judgment_agent/workflows/rules.py`
- Test: `backend/tests/test_workflows_rules.py`

**Interfaces:**
- Consumes: `check_write_fields`（Task 12）、`WriteSink` 协议（Task 17）。
- Produces: `CONDITIONS: dict[str, Callable[[dict, dict], bool]]`、`evaluate_condition(cond: dict | None, output: dict) -> bool`；`RuleContext`、`RuleFailure(RuntimeError)`、`RULES: dict[str, Callable[[RuleContext, dict], dict]]`，含 `release_decision`、`ensure_task`、`read_baseline`、`build_assignment_plan`、`assemble_forms`、`finalize_handoff`、`end_unrelated`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_workflows_rules.py
import pytest

from judgment_agent.workflows.conditions import CONDITIONS, evaluate_condition
from judgment_agent.workflows.rules import RuleContext, RuleFailure, release_decision, build_assignment_plan


def ctx(**over):
    base = dict(run_id="r1", tenant_id="demo", event_id="EVT-CORN-001", mode="execute",
                language="zh", state={"business_version": "v1", "reports": [
                    {"analyst_id": "market_1", "agent": "market_analyst"},
                    {"analyst_id": "data_1", "agent": "data_analyst"}]},
                outputs={}, sink=object())
    base.update(over)
    return RuleContext(**base)


def test_conditions_registry_and_eval():
    assert set(CONDITIONS) >= {"related", "confidence_gte", "confidence_lt", "decision"}
    assert evaluate_condition(None, {}) is True
    assert evaluate_condition({"name": "related", "params": {"value": True}},
                              {"related": True}) is True
    assert evaluate_condition({"name": "decision", "params": {"value": "approved"}},
                              {"decision": "approved"}) is True


def test_release_decision_thresholds():
    assert release_decision(ctx(outputs={"initial_judge": {"related": True, "confidence": 95}}),
                            {"threshold": 80})["decision"] == "approved"
    assert release_decision(ctx(outputs={"initial_judge": {"related": True, "confidence": 40}}),
                            {"threshold": 80})["decision"] == "needs_human"
    assert release_decision(ctx(outputs={"initial_judge": {"related": False, "confidence": 95}}),
                            {"threshold": 80})["decision"] == "rejected"


def test_assignment_plan_units_are_deterministic_and_unique():
    plan = build_assignment_plan(ctx(outputs={"split_topics": {"topics": [
        {"topic_no": 1}, {"topic_no": 2}]}}), {})
    keys = [u["unit_key"] for u in plan["units"]]
    assert keys == ["v1:1:market_1", "v1:1:data_1", "v1:2:market_1", "v1:2:data_1"]
    assert len(set(keys)) == 4
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_workflows_rules.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/workflows/conditions.py
from collections.abc import Callable

CONDITIONS: dict[str, Callable[[dict, dict], bool]] = {
    "related": lambda out, params: bool(out.get("related")) is bool(params.get("value")),
    "confidence_gte": lambda out, params: float(out.get("confidence", -1)) >= float(params.get("value", 0)),
    "confidence_lt": lambda out, params: float(out.get("confidence", 101)) < float(params.get("value", 100)),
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
```

```python
# backend/app/judgment_agent/workflows/rules.py
from dataclasses import dataclass, field
from typing import Any

from judgment_agent.validators.mapping import check_write_fields

FORM_GROUPS = ("event", "snapshot", "task", "topics", "analyst_plan", "analyst_results",
               "dispatch_log", "evaluation")


class RuleFailure(RuntimeError):
    pass


@dataclass(frozen=True)
class RuleContext:
    run_id: str
    tenant_id: str
    event_id: str
    mode: str
    language: str
    state: dict
    outputs: dict[str, dict] = field(default_factory=dict)
    sink: Any = None


def release_decision(ctx: RuleContext, params: dict) -> dict:
    judge = ctx.outputs.get("initial_judge") or {}
    if int(judge.get("confidence", 0)) < 0:
        raise RuleFailure("缺少初判结果")
    if not judge.get("related", False):
        return {"decision": "rejected"}
    if int(judge.get("confidence", 0)) < int(params.get("threshold", 80)):
        return {"decision": "needs_human"}
    return {"decision": "approved"}


def ensure_task(ctx: RuleContext, params: dict) -> dict:
    business_version = ctx.state.get("business_version", "v1")
    result = ctx.sink.create_task(event_id=ctx.event_id, business_version=business_version)
    return {"task_id": result["task_id"], "business_version": business_version,
            "persisted": result.get("persisted", True)}


def read_baseline(ctx: RuleContext, params: dict) -> dict:
    task = ctx.outputs.get("ensure_task") or {}
    data = ctx.sink.read_baseline(task_id=task.get("task_id", ""), event_id=ctx.event_id,
                                  business_version=task.get("business_version", "v1"))
    if not data or not data.get("indicators"):
        raise RuleFailure("必需底数缺失，阻断拆题")
    return {"baseline": data, "task_id": task.get("task_id"),
            "business_version": task.get("business_version", "v1")}


def build_assignment_plan(ctx: RuleContext, params: dict) -> dict:
    topics = (ctx.outputs.get("split_topics") or {}).get("topics") or []
    reports = ctx.state.get("reports") or []
    task_version = ctx.state.get("business_version", "v1")
    units = []
    for topic in topics:
        for report in reports:
            units.append({
                "unit_key": f"{task_version}:{topic['topic_no']}:{report['analyst_id']}",
                "topic_no": topic["topic_no"], "analyst_id": report["analyst_id"],
                "agent": report["agent"], "task_version": task_version,
            })
    if not units:
        raise RuleFailure("没有可分配的单元")
    return {"task_version": task_version, "units": units}


def assemble_forms(ctx: RuleContext, params: dict) -> dict:
    task = ctx.outputs.get("ensure_task") or {}
    form = ctx.sink.read_form(task.get("task_id", ""),
                              business_version=task.get("business_version", "v1"))
    groups = form.get("groups") or {}
    missing = [name for name in FORM_GROUPS if name not in groups]
    plan = ctx.outputs.get("plan_assignment") or {}
    expected_units = {u["unit_key"] for u in plan.get("units", [])}
    results = groups.get("analyst_results") or {}
    missing_units = sorted(expected_units - set(results))
    if missing or missing_units:
        raise RuleFailure(f"表单不齐备: groups={missing} units={missing_units}")
    for unit_key, fields in results.items():
        check_write_fields(fields)
    return {"groups": list(FORM_GROUPS), "units": len(expected_units), "consistent": True}


def finalize_handoff(ctx: RuleContext, params: dict) -> dict:
    card = ctx.outputs.get("recheck_card") or ctx.outputs.get("check_card") or {}
    return {"handoff_status": "READY_FOR_REPORT", "card": card, "published": False}


def end_unrelated(ctx: RuleContext, params: dict) -> dict:
    return {"outcome": "unrelated"}


RULES = {
    "release_decision": release_decision,
    "ensure_task": ensure_task,
    "read_baseline": read_baseline,
    "build_assignment_plan": build_assignment_plan,
    "assemble_forms": assemble_forms,
    "finalize_handoff": finalize_handoff,
    "end_unrelated": end_unrelated,
}
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_workflows_rules.py -q` → 全通过
```bash
git add backend/app/judgment_agent/workflows/conditions.py backend/app/judgment_agent/workflows/rules.py backend/tests/test_workflows_rules.py
git commit -m "feat: 增加流程条件与确定性规则注册"
```

---

<!-- openspec-task: 5.2 -->
### Task 19: 统一执行器 runtime/executor.py

**Files:**
- Create: `backend/app/judgment_agent/runtime/executor.py`
- Modify: `backend/app/judgment_agent/models/offline.py`（追加 `offline_output`）
- Test: `backend/tests/test_executor.py`

**Interfaces:**
- Consumes: `build_agent`（Task 11）、`validate_node_output`（Task 12）、`evaluate_condition`/`RULES`（Task 18）、`emit_event`（Task 13）、`agent_spec`（Task 5）。
- Produces: `ExecutionContext`、`NodeExecutionError(RuntimeError)`、`NodeExecutor(ctx, sink, db)`，方法 `execute(node: dict, payload: dict) -> dict`；`models/offline.py:offline_output(role: str, *, scenario: str = "default", inputs: dict | None = None) -> dict`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_executor.py
import pytest

from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import seed_demo
from judgment_agent.core.snapshot import build_snapshot
from judgment_agent.runtime.executor import ExecutionContext, NodeExecutionError, NodeExecutor
from judgment_agent.models.offline import offline_output


def make_ctx(db, scenario="default"):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
        snapshot = build_snapshot(session, tenant_id="demo", flow_code="corn-judgment")
    return ExecutionContext(run_id="run-1", tenant_id="demo", user_id="ops", event_id="EVT-CORN-001",
                            mode="execute", language="zh", scenario=scenario, snapshot=snapshot,
                            config=AppConfig(), db=db, state={}, outputs={})


def test_offline_agent_node_returns_contract_valid_output(db):
    ctx = make_ctx(db)
    executor = NodeExecutor(ctx, sink=None)
    node = {"id": "classify", "type": "AGENT", "agent": "classifier"}
    out = executor.execute(node, {"event_id": "EVT-CORN-001"})
    assert out["related"] is True and out["confidence"] == 95


def test_low_confidence_scenario(db):
    ctx = make_ctx(db, scenario="low_confidence")
    out = NodeExecutor(ctx, sink=None).execute(
        {"id": "classify", "type": "AGENT", "agent": "classifier"}, {})
    assert out["confidence"] == 40


def test_function_node_rejects_unknown(db):
    ctx = make_ctx(db)
    with pytest.raises(NodeExecutionError):
        NodeExecutor(ctx, sink=None).execute({"id": "x", "type": "FUNCTION", "function": "nope"}, {})


def test_human_node_not_executable(db):
    ctx = make_ctx(db)
    with pytest.raises(NodeExecutionError):
        NodeExecutor(ctx, sink=None).execute({"id": "h", "type": "HUMAN"}, {})


def test_offline_output_unknown_role_defaults():
    assert offline_output("classifier")["related"] is True
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_executor.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# 追加到 backend/app/judgment_agent/models/offline.py
def offline_output(role: str, *, scenario: str = "default", inputs: dict | None = None) -> dict:
    inputs = inputs or {}
    base_confidence = 40 if scenario == "low_confidence" else 95
    if role == "classifier":
        if scenario == "unrelated":
            return {"related": False, "confidence": 90, "reason": "与玉米供应链不相关"}
        return {"related": True, "confidence": base_confidence, "reason": "到港量变化影响供给"}
    if role == "graph_analyst":
        return {"path": ["玉米到港量", "C51", "现货价"], "source": "SYNTHETIC"}
    if role == "initial_judge":
        return {"related": True, "confidence": base_confidence, "reason": "走势初判：偏紧"}
    if role == "topic_splitter":
        limit = int((inputs.get("baseline") or {}).get("split_limit", 3))
        return {"topics": [{"topic_no": i + 1, "title": f"分析题 {i + 1}"} for i in range(limit)]}
    if role in ("market_analyst", "data_analyst"):
        return {"summary": f"{role} 分析完成", "fields": {
            "topic_no": inputs.get("topic_no", 1), "summary": f"{role} 到港量下降",
            "indicator_value": 2380, "indicator_unit": "元/吨", "source": "SYNTHETIC",
            "analyst_id": inputs.get("analyst_id", role)},
            "evidence": ["indicator_query: C51=2380 元/吨 SYNTHETIC"]}
    if role in ("cross_analyst", "card_checker"):
        return {"decision": "pass", "reason": "八组表单一致"}
    return {"role": role, "ok": True}
```

```python
# backend/app/judgment_agent/runtime/executor.py
import json
from dataclasses import dataclass, field
from typing import Any

from judgment_agent.agents.factory import build_agent, describe_mounts
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.snapshot import agent_spec
from judgment_agent.models.offline import offline_output
from judgment_agent.observability.events import emit_event
from judgment_agent.validators.contracts import ContractError, validate_node_output
from judgment_agent.workflows.conditions import evaluate_condition
from judgment_agent.workflows.rules import RULES, RuleContext, RuleFailure

AGENT_CONTRACTS = {
    "classifier": "classification",
    "initial_judge": "initial_judge",
    "topic_splitter": "topic_split",
    "market_analyst": "analysis",
    "data_analyst": "analysis",
    "card_checker": "card_check",
}


class NodeExecutionError(RuntimeError):
    pass


@dataclass(frozen=True)
class ExecutionContext:
    run_id: str
    tenant_id: str
    user_id: str
    event_id: str
    mode: str
    language: str
    scenario: str
    snapshot: dict
    config: AppConfig
    db: Db
    state: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)


class NodeExecutor:
    def __init__(self, ctx: ExecutionContext, sink: Any):
        self.ctx = ctx
        self.sink = sink

    def execute(self, node: dict, payload: dict) -> dict:
        ntype = node.get("type")
        if ntype == "AGENT":
            return self.execute_agent_node(node, payload)
        if ntype == "FUNCTION":
            return self.execute_function_node(node, payload)
        raise NodeExecutionError(f"HUMAN 节点由等待点推进: {node.get('id')}")

    def execute_function_node(self, node: dict, payload: dict) -> dict:
        name = node.get("function")
        func = RULES.get(name)
        if func is None:
            raise NodeExecutionError(f"未注册规则: {name!r}")
        rule_ctx = RuleContext(
            run_id=self.ctx.run_id, tenant_id=self.ctx.tenant_id, event_id=self.ctx.event_id,
            mode=self.ctx.mode, language=self.ctx.language, state=self.ctx.state,
            outputs=self.ctx.outputs, sink=self.sink)
        try:
            return func(rule_ctx, node.get("params") or {})
        except (RuleFailure, ValueError) as exc:
            raise NodeExecutionError(str(exc)) from exc

    def execute_agent_node(self, node: dict, payload: dict) -> dict:
        agent_code = payload.get("agent") or node.get("agent")
        if not agent_code:
            raise NodeExecutionError("AGENT 节点缺少 agent")
        try:
            spec = agent_spec(self.ctx.snapshot, agent_code)
        except Exception as exc:
            raise NodeExecutionError(str(exc)) from exc
        outputs = offline_output(agent_code, scenario=self.ctx.scenario, inputs=payload)
        # 离线模型只返回 JSON 字符串；真实模型走真实 Agno Agent.run
        model_outputs = {"default": json.dumps(outputs, ensure_ascii=False)}
        agent = build_agent(spec, tenant_id=self.ctx.tenant_id, user_id=self.ctx.user_id,
                            run_id=self.ctx.run_id, config=self.ctx.config, grants=frozenset(),
                            role=agent_code, outputs=model_outputs,
                            extra={"scenario": self.ctx.scenario})
        run = agent.run(json.dumps(payload, ensure_ascii=False))
        contracts = AGENT_CONTRACTS.get(agent_code)
        raw = run.content
        try:
            result = validate_node_output(contracts, raw) if contracts else {
                "content": str(raw)[:500]}
        except ContractError as exc:
            raise NodeExecutionError(str(exc)) from exc
        with self.ctx.db.session_factory() as session:
            emit_event(session, run_id=self.ctx.run_id, node_id=node.get("id"),
                       kind="agent_node", payload={
                           "mounted": describe_mounts(spec),
                           "used_tools": [t.tool_name for t in (run.tools or [])],
                           "model": spec["model"]["model_id"], "output": result})
            session.commit()
        return result
```

> 说明：`execute_agent_node` 里 `validate_node_output(contracts, raw)` 在 `contracts is None` 时不调用；上面条件分支写法以实际实现为准（如 `contracts` 未映射时返回原始 JSON 解析）。测试里 `sink=None` 仅覆盖纯函数/离线 AGENT 路径，规则节点测试在 Task 18 覆盖。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_executor.py -q` → 全通过
```bash
git add backend/app/judgment_agent/runtime/executor.py backend/app/judgment_agent/models/offline.py backend/tests/test_executor.py
git commit -m "feat: 增加按节点类型分派的统一执行器"
```

---

<!-- openspec-task: 5.3 -->
### Task 20: 持久队列与单元租约 runtime/queue.py

**Files:**
- Create: `backend/app/judgment_agent/runtime/queue.py`
- Test: `backend/tests/test_queue.py`

**Interfaces:**
- Consumes: `flow_job` 表（Task 2）、`QueueConfig`（Task 1）。
- Produces: `Job` dataclass（`job_id, run_id, node_id, unit_key, payload, attempts, max_attempts, idempotency_key, agent_code, topic_no, analyst_id, task_version`）、`make_idempotency_key(tenant_id, task_version, unit_key, operation="WRITE_ANALYSIS") -> str`、`JobQueue(db, config)`（`enqueue(...) -> bool`、`claim(now=None) -> list[Job]`、`complete(job_id, result) -> bool`、`fail(job_id, error) -> None`、`active_count(now=None) -> int`）。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_queue.py
from datetime import datetime, timedelta, timezone

from judgment_agent.core.config import QueueConfig
from judgment_agent.runtime.queue import JobQueue, make_idempotency_key


def _enqueue(queue, unit="u1", key=None):
    return queue.enqueue(run_id="run-1", node_id="analyst_units", unit_key=unit, payload={"topic_no": 1},
                         idempotency_key=key or f"idem-{unit}", max_attempts=3, agent_code="data_analyst",
                         topic_no=1, analyst_id="data_1", task_version="v1")


def test_enqueue_dedupes_by_run_and_unit(db):
    q = JobQueue(db, QueueConfig())
    assert _enqueue(q) is True
    assert _enqueue(q) is False  # 同 (run_id, unit_key) 不重复入队


def test_claim_respects_concurrency_cap_and_lease_reclaim(db):
    cfg = QueueConfig(max_concurrent_units=4, lease_seconds=30, max_attempts=3)
    q = JobQueue(db, cfg)
    for i in range(6):
        _enqueue(q, unit=f"u{i}")
    now = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
    first = q.claim(now=now)
    assert len(first) == 4 and q.active_count(now=now) == 4
    assert q.claim(now=now) == []
    later = now + timedelta(seconds=31)
    reclaimed = q.claim(now=later)
    assert len(reclaimed) == 4 and all(job.attempts == 2 for job in reclaimed)


def test_complete_idempotent_and_fail_after_max_attempts(db):
    q = JobQueue(db, QueueConfig(max_attempts=2, lease_seconds=1))
    _enqueue(q, unit="u1")
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    job = q.claim(now=now)[0]
    assert q.complete(job.job_id, {"ok": True}) is True
    assert q.complete(job.job_id, {"ok": True}) is False
    _enqueue(q, unit="u2")
    j2 = q.claim(now=now)[0]
    q.fail(j2.job_id, {"error": "timeout"})
    j3 = q.claim(now=now + timedelta(seconds=2))[0]
    q.fail(j3.job_id, {"error": "timeout"})
    assert q.claim(now=now + timedelta(seconds=10)) == []


def test_idempotency_key_stable():
    k1 = make_idempotency_key("demo", "v1", "v1:1:data_1")
    k2 = make_idempotency_key("demo", "v1", "v1:1:data_1")
    assert k1 == k2 and len(k1) == 64
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_queue.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/runtime/queue.py
import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from judgment_agent.core.config import QueueConfig
from judgment_agent.core.db import Db


@dataclass(frozen=True)
class Job:
    job_id: str
    run_id: str
    node_id: str
    unit_key: str
    payload: dict
    attempts: int
    max_attempts: int
    idempotency_key: str
    agent_code: str | None = None
    topic_no: int | None = None
    analyst_id: str | None = None
    task_version: str | None = None


def make_idempotency_key(tenant_id: str, task_version: str, unit_key: str,
                         operation: str = "WRITE_ANALYSIS") -> str:
    raw = f"{tenant_id}|{task_version}|{unit_key}|{operation}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _utc(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


class JobQueue:
    def __init__(self, db: Db, config: QueueConfig):
        self._db = db
        self._config = config

    def enqueue(self, *, run_id: str, node_id: str, unit_key: str, payload: dict,
                idempotency_key: str, max_attempts: int | None = None,
                agent_code: str | None = None, topic_no: int | None = None,
                analyst_id: str | None = None, task_version: str | None = None) -> bool:
        with self._db.engine.begin() as conn:
            result = conn.execute(text("""
                INSERT INTO phase2.flow_job (job_id, run_id, node_id, unit_key, payload,
                    idempotency_key, max_attempts, agent_code, topic_no, analyst_id, task_version)
                VALUES (:job_id, :run_id, :node_id, :unit_key, CAST(:payload AS jsonb),
                    :idempotency_key, :max_attempts, :agent_code, :topic_no, :analyst_id, :task_version)
                ON CONFLICT (run_id, unit_key) DO NOTHING
            """), {
                "job_id": uuid.uuid4().hex, "run_id": run_id, "node_id": node_id,
                "unit_key": unit_key, "payload": __import__("json").dumps(payload),
                "idempotency_key": idempotency_key,
                "max_attempts": max_attempts or self._config.max_attempts,
                "agent_code": agent_code, "topic_no": topic_no, "analyst_id": analyst_id,
                "task_version": task_version,
            })
            return result.rowcount == 1

    def active_count(self, now: datetime | None = None) -> int:
        moment = _utc(now)
        with self._db.engine.connect() as conn:
            return conn.execute(text(
                "SELECT count(*) FROM phase2.flow_job WHERE status='running' AND leased_until > :now"
            ), {"now": moment}).scalar_one()

    def claim(self, now: datetime | None = None) -> list[Job]:
        moment = _utc(now)
        with self._db.engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('jf-queue'))"))
            conn.execute(text("""
                UPDATE phase2.flow_job SET status='failed', error=CAST(:err AS jsonb), updated_at=:now
                WHERE status='running' AND leased_until <= :now AND attempts >= max_attempts
            """), {"now": moment, "err": '{"error": "lease_expired"}'})
            conn.execute(text("""
                UPDATE phase2.flow_job SET status='queued', leased_until=NULL, updated_at=:now
                WHERE status='running' AND leased_until <= :now AND attempts < max_attempts
            """), {"now": moment})
            active = conn.execute(text(
                "SELECT count(*) FROM phase2.flow_job WHERE status='running' AND leased_until > :now"
            ), {"now": moment}).scalar_one()
            slots = self._config.max_concurrent_units - int(active)
            if slots <= 0:
                return []
            rows = conn.execute(text("""
                SELECT job_id, run_id, node_id, unit_key, payload, attempts, max_attempts,
                       idempotency_key, agent_code, topic_no, analyst_id, task_version
                FROM phase2.flow_job WHERE status='queued'
                ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT :slots
            """), {"slots": slots}).mappings().all()
            until = moment + timedelta(seconds=self._config.lease_seconds)
            for row in rows:
                conn.execute(text("""
                    UPDATE phase2.flow_job SET status='running', attempts=attempts+1,
                        leased_until=:until, updated_at=:now WHERE job_id=:job_id
                """), {"until": until, "now": moment, "job_id": row["job_id"]})
            return [Job(**dict(row), attempts=row["attempts"] + 1) for row in rows]

    def complete(self, job_id: str, result: dict) -> bool:
        with self._db.engine.begin() as conn:
            res = conn.execute(text("""
                UPDATE phase2.flow_job SET status='done', result=CAST(:result AS jsonb),
                    leased_until=NULL, updated_at=now()
                WHERE job_id=:job_id AND status='running'
            """), {"job_id": job_id, "result": __import__("json").dumps(result, ensure_ascii=False)})
            return res.rowcount == 1

    def fail(self, job_id: str, error: dict) -> None:
        import json

        with self._db.engine.begin() as conn:
            row = conn.execute(text(
                "SELECT attempts, max_attempts FROM phase2.flow_job WHERE job_id=:job_id"
            ), {"job_id": job_id}).mappings().first()
            if row is None:
                return
            final = row["attempts"] >= row["max_attempts"]
            conn.execute(text("""
                UPDATE phase2.flow_job SET status=:status, error=CAST(:error AS jsonb),
                    leased_until=NULL, updated_at=now() WHERE job_id=:job_id
            """), {"status": "failed" if final else "queued", "error": json.dumps(error),
                   "job_id": job_id})
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_queue.py -q`（有隔离库时）→ 全通过
```bash
git add backend/app/judgment_agent/runtime/queue.py backend/tests/test_queue.py
git commit -m "feat: 增加 PostgreSQL 持久队列、并发上限与租约恢复"
```

---

<!-- openspec-task: 5.4 -->
### Task 21: 引擎推进：分支、并行汇合与去重 runtime/engine.py

**Files:**
- Create: `backend/app/judgment_agent/runtime/engine.py`
- Test: `backend/tests/test_engine.py`

**Interfaces:**
- Consumes: `build_snapshot`/`snapshot_digest`（Task 5）、`JobQueue`（Task 20）、`evaluate_condition`（Task 18）、表（Task 2）。
- Produces: `start_run(db, config, *, tenant_id, user_id, event_id, flow_code, flow_version=None, mode="execute", scenario="default", language="zh", business_version="v1") -> str`、`advance_run(db, config, run_id, now=None) -> str`、`on_job_done(db, config, job, result) -> None`、`ensure_wait(db, run_id, node_id, kind, payload) -> str`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_engine.py
from sqlalchemy import select

from judgment_agent.core.config import AppConfig, QueueConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_job, flow_run
from judgment_agent.runtime.engine import advance_run, on_job_done, start_run
from judgment_agent.runtime.queue import JobQueue


def test_unrelated_event_ends_before_judge(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment", scenario="unrelated")
    # start_run 只为入口节点 classify 入队一个 job
    with db.session_factory() as session:
        jobs = session.execute(select(flow_job).where(flow_job.c.run_id == run_id)).mappings().all()
    assert len(jobs) == 1 and jobs[0]["node_id"] == "classify"
    q = JobQueue(db, QueueConfig())
    job = q.claim()[0]
    q.complete(job.job_id, {"related": False, "confidence": 90})
    on_job_done(db, AppConfig(), job, {"related": False, "confidence": 90})
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(flow_run.c.run_id == run_id)).mappings().one()
        state = run["state"]
    assert "end_unrelated" in state["outputs"] and "initial_judge" not in state["outputs"]
    assert run["status"] == "completed"
    assert run["handoff_status"] is None


def test_parallel_join_waits_for_both_branches(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment")
    q = JobQueue(db, QueueConfig())
    for job in q.claim():
        result = {"related": True, "confidence": 95} if job.node_id == "classify" else {"path": ["C51"]}
        q.complete(job.job_id, result)
        on_job_done(db, AppConfig(), job, result)
    status = advance_run(db, AppConfig(), run_id)
    with db.session_factory() as session:
        jobs = session.execute(select(flow_job).where(flow_job.c.run_id == run_id)).mappings().all()
    pending_nodes = {j["node_id"] for j in jobs if j["status"] == "queued"}
    assert "initial_judge" in pending_nodes
    assert status == "running"
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_engine.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/runtime/engine.py
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.snapshot import build_snapshot, snapshot_digest
from judgment_agent.core.tables import flow_job, flow_run, flow_wait
from judgment_agent.runtime.queue import Job, JobQueue, make_idempotency_key
from judgment_agent.workflows.conditions import evaluate_condition

TERMINAL = ("completed", "failed", "cancelled")


def start_run(db: Db, config: AppConfig, *, tenant_id: str, user_id: str, event_id: str,
              flow_code: str, flow_version: int | None = None, mode: str = "execute",
              scenario: str = "default", language: str = "zh", business_version: str = "v1") -> str:
    with db.session_factory() as session:
        snapshot = build_snapshot(session, tenant_id=tenant_id, flow_code=flow_code,
                                  flow_version=flow_version)
        digest = snapshot_digest(snapshot)
        run_id = "run-" + uuid.uuid4().hex[:12]
        session.execute(insert(flow_run).values(
            run_id=run_id, tenant_id=tenant_id, user_id=user_id, event_id=event_id,
            flow_code=flow_code, flow_version=snapshot["flow_version"], snapshot=snapshot,
            snapshot_sha256=digest, mode=mode, language=language, status="created",
            state={"scenario": scenario, "business_version": business_version,
                   "outputs": {}, "reports": []}))
        session.commit()
    advance_run(db, config, run_id)
    return run_id


def ensure_wait(db: Db, run_id: str, node_id: str, kind: str, payload: dict) -> str:
    with db.engine.begin() as conn:
        existing = conn.execute(text(
            "SELECT wait_id FROM phase2.flow_wait WHERE run_id=:r AND node_id=:n AND status='pending'"
        ), {"r": run_id, "n": node_id}).scalar_one_or_none()
        if existing:
            return existing
        wait_id = "wait-" + uuid.uuid4().hex[:10]
        conn.execute(text("""
            INSERT INTO phase2.flow_wait (wait_id, run_id, node_id, kind, payload)
            VALUES (:w, :r, :n, :k, CAST(:p AS jsonb))
        """), {"w": wait_id, "r": run_id, "n": node_id, "k": kind, "p": json.dumps(payload)})
        return wait_id


def advance_run(db: Db, config: AppConfig, run_id: str, now: datetime | None = None) -> str:
    q = JobQueue(db, config.queue)
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT * FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"), {"r": run_id}).mappings().first()
        if run is None:
            raise ValueError(f"运行不存在: {run_id}")
        if run["status"] in TERMINAL:
            return run["status"]
        snapshot = run["snapshot"]
        graph = snapshot["graph"]
        state = dict(run["state"] or {})
        outputs = state.setdefault("outputs", {})
        waits = conn.execute(text(
            "SELECT * FROM phase2.flow_wait WHERE run_id=:r"), {"r": run_id}).mappings().all()
        wait_by_node = {w["node_id"]: dict(w) for w in waits}
        for node_id, wait in wait_by_node.items():
            if wait["status"] == "approved" and node_id not in outputs:
                outputs[node_id] = {"decision": "approved",
                                    "reports": list(state.get("reports", []))}
        jobs = conn.execute(text(
            "SELECT node_id, unit_key, status, result FROM phase2.flow_job WHERE run_id=:r"),
            {"r": run_id}).mappings().all()
        active_nodes = {j["node_id"] for j in jobs if j["status"] in ("queued", "running")}
        failed_nodes = {j["node_id"] for j in jobs if j["status"] == "failed"}
        done_jobs = [j for j in jobs if j["status"] == "done"]
        input_edges = {}
        for edge in graph["edges"]:
            input_edges.setdefault(edge["to"], []).append(edge)
        for node in graph["nodes"]:
            nid = node["id"]
            if nid in outputs or nid in active_nodes or nid in failed_nodes:
                continue
            if node["type"] == "HUMAN" and nid in wait_by_node:
                continue
            incoming = input_edges.get(nid, [])
            if nid != graph["entry"]:
                if not incoming:
                    continue
                if any(e["from"] not in outputs for e in incoming):
                    continue
                if not all(evaluate_condition(e.get("condition"), outputs[e["from"]])
                           for e in incoming):
                    continue
            elif incoming:
                continue
            if node["type"] == "HUMAN":
                kind = (node.get("params") or {}).get("kind") or "human"
                ensure_wait(db, run_id, nid, kind, {"node": node})
                continue
            if node["type"] == "AGENT" and node.get("fan_out") == "units":
                plan = state.get("plan") or {}
                units = plan.get("units") or []
                for unit in units:
                    q.enqueue(run_id=run_id, node_id=nid, unit_key=unit["unit_key"],
                              payload={"unit": unit, "agent": unit["agent"]},
                              idempotency_key=make_idempotency_key(
                                  run["tenant_id"], unit["task_version"], unit["unit_key"]),
                              agent_code=unit["agent"], topic_no=unit["topic_no"],
                              analyst_id=unit["analyst_id"], task_version=unit["task_version"])
                continue
            if "facts" in node:
                outputs[nid] = node["facts"]
                continue
            q.enqueue(run_id=run_id, node_id=nid, unit_key=f"node:{nid}",
                      payload={"node_id": nid},
                      idempotency_key=make_idempotency_key(run["tenant_id"], "", f"node:{nid}", "NODE"))
        # fan-out 汇合：所有单元 done 才汇合，且只汇合一次
        for node in graph["nodes"]:
            if node.get("fan_out") != "units" or node["id"] in outputs:
                continue
            unit_keys = {u["unit_key"] for u in (state.get("plan") or {}).get("units", [])}
            done_by_unit = {j["unit_key"]: j["result"] for j in done_jobs if j["node_id"] == node["id"]}
            if unit_keys and unit_keys <= set(done_by_unit) and not state.get("joined"):
                merged = conn.execute(text(
                    "UPDATE phase2.flow_run SET joined_at=now() WHERE run_id=:r AND joined_at IS NULL RETURNING joined_at"
                ), {"r": run_id}).scalar_one_or_none()
                if merged is not None:
                    state["joined"] = True
                    outputs[node["id"]] = {"units": done_by_unit}
        wait_pending = any(w["status"] == "pending" for w in wait_by_node.values())
        in_flight = conn.execute(text(
            "SELECT count(*) FROM phase2.flow_job WHERE run_id=:r AND status IN ('queued','running')"
        ), {"r": run_id}).scalar_one()
        failed = conn.execute(text(
            "SELECT count(*) FROM phase2.flow_job WHERE run_id=:r AND status='failed'"
        ), {"r": run_id}).scalar_one()
        handoff = None
        for node in graph["nodes"]:
            out = outputs.get(node["id"]) or {}
            if out.get("handoff_status"):
                handoff = out["handoff_status"]
        if wait_pending:
            status = "waiting"
        elif in_flight:
            status = "running"
        elif failed:
            status = "failed"
        else:
            status = "completed"
        conn.execute(text("""
            UPDATE phase2.flow_run SET state=CAST(:state AS jsonb), status=:status,
                handoff_status=COALESCE(:handoff, handoff_status), updated_at=now() WHERE run_id=:r
        """), {"state": json.dumps(state, ensure_ascii=False), "status": status,
               "handoff": handoff, "r": run_id})
        return status


def on_job_done(db: Db, config: AppConfig, job: Job, result: dict) -> None:
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT state, snapshot FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"),
            {"r": job.run_id}).mappings().first()
        state = dict(run["state"] or {})
        outputs = state.setdefault("outputs", {})
        graph = run["snapshot"]["graph"]
        node = next(n for n in graph["nodes"] if n["id"] == job.node_id)
        if node.get("fan_out") == "units":
            state.setdefault("fanout_results", {}).setdefault(job.node_id, {})[job.unit_key] = result
        else:
            outputs[job.node_id] = result
        conn.execute(text(
            "UPDATE phase2.flow_run SET state=CAST(:s AS jsonb), updated_at=now() WHERE run_id=:r"
        ), {"s": json.dumps(state, ensure_ascii=False), "r": job.run_id})
    advance_run(db, config, job.run_id)
```

> 实现说明：fanout 结果汇总写回 `outputs[node_id]` 时，`done_jobs` 来自 `flow_job.result`，所以 `worker` 必须先 `queue.complete(job_id, result)` 再调用 `on_job_done`（或由 `on_job_done` 吞并这两个动作）。`state["fanout_results"]` 为可选补充，二者保持同一份数据来源。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_engine.py -q`（有隔离库时）→ 通过
```bash
git add backend/app/judgment_agent/runtime/engine.py backend/tests/test_engine.py
git commit -m "feat: 增加流程引擎推进、分支与并行汇合去重"
```

---

<!-- openspec-task: 5.5 -->
### Task 22: 人工等待恢复与报到后动态分派

**Files:**
- Create: `backend/app/judgment_agent/runtime/waits.py`
- Create: `backend/app/judgment_agent/runtime/dispatch.py`
- Test: `backend/tests/test_waits_dispatch.py`

**Interfaces:**
- Consumes: `engine.advance_run`（Task 21）、`emit_event`（Task 13）、表（Task 2）。
- Produces: `waits.submit_decision(db, config, *, run_id, wait_id, decision, actor) -> dict`；`waits.PermissionDenied / ConflictError`；`dispatch.register_reports(db, config, *, run_id, wait_id, reports, actor) -> int`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_waits_dispatch.py
import pytest
from sqlalchemy import select

from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_run, flow_wait
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.waits import ConflictError, PermissionDenied, submit_decision

OPS = Actor(tenant_id="demo", user_id="ops", role="operator")
VIEWER = Actor(tenant_id="demo", user_id="viewer", role="viewer")
OTHER = Actor(tenant_id="other", user_id="x", role="operator")


def _wait(db, run_id):
    with db.session_factory() as session:
        return session.execute(select(flow_wait).where(flow_wait.c.run_id == run_id)).mappings().first()


def test_duplicate_and_conflicting_decisions(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment",
                       scenario="low_confidence")
    # 驱动到 human_confirm 等待点（测试内联完成 classify/graph_path/initial_judge/release_gate 队列）
    from judgment_agent.runtime.queue import JobQueue
    from judgment_agent.runtime.engine import on_job_done
    q = JobQueue(db, AppConfig().queue)
    outputs = {"classify": {"related": True, "confidence": 40}, "graph_path": {"path": []},
               "initial_judge": {"related": True, "confidence": 40},
               "release_gate": {"decision": "needs_human"}}
    while True:
        jobs = q.claim()
        if not jobs:
            break
        for job in jobs:
            result = outputs.get(job.node_id, {"related": True, "confidence": 40})
            q.complete(job.job_id, result)
            on_job_done(db, AppConfig(), job, result)
    wait = _wait(db, run_id)
    assert wait is not None and wait["status"] == "pending"

    with pytest.raises(PermissionDenied):
        submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                        decision="approve", actor=VIEWER)
    with pytest.raises(PermissionDenied):
        submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                        decision="approve", actor=OTHER)

    submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                    decision="approve", actor=OPS)
    duplicate = submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                                decision="approve", actor=OPS)
    assert duplicate["status"] == "approved"
    with pytest.raises(ConflictError):
        submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                        decision="reject", actor=OPS)
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] != "cancelled"
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_waits_dispatch.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/auth/context.py
from dataclasses import dataclass


@dataclass(frozen=True)
class Actor:
    tenant_id: str
    user_id: str
    role: str  # operator | viewer
```

```python
# backend/app/judgment_agent/runtime/waits.py
import json
from dataclasses import asdict

from sqlalchemy import insert, text

from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.tables import run_event
from judgment_agent.runtime.engine import advance_run


class PermissionDenied(PermissionError):
    pass


class ConflictError(ValueError):
    pass


def submit_decision(db: Db, config: AppConfig, *, run_id: str, wait_id: str,
                    decision: str, actor: Actor) -> dict:
    if decision not in ("approve", "reject"):
        raise ConflictError(f"非法决定: {decision}")
    if actor.role != "operator":
        raise PermissionDenied("只读用户不能恢复等待节点")
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT tenant_id, status FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"),
            {"r": run_id}).mappings().first()
        if run is None or run["tenant_id"] != actor.tenant_id:
            raise PermissionDenied("运行不属于当前租户")
        wait = conn.execute(text(
            "SELECT wait_id, node_id, status, decision FROM phase2.flow_wait "
            "WHERE wait_id=:w AND run_id=:r FOR UPDATE"),
            {"w": wait_id, "r": run_id}).mappings().first()
        if wait is None:
            raise ConflictError("等待点不存在")
        if wait["status"] != "pending":
            previous = (wait["decision"] or {}).get("decision")
            if previous == decision:
                return {"wait_id": wait_id, "status": wait["status"]}
            raise ConflictError("等待点已有冲突决定")
        new_status = "approved" if decision == "approve" else "rejected"
        conn.execute(text("""
            UPDATE phase2.flow_wait SET status=:s, decision=CAST(:d AS jsonb),
                decided_by=:by, decided_at=now() WHERE wait_id=:w
        """), {"s": new_status, "w": wait_id,
               "d": json.dumps({"decision": decision, "actor": asdict(actor)}, ensure_ascii=False),
               "by": actor.user_id})
        conn.execute(insert(run_event).values(
            run_id=run_id, node_id=wait["node_id"], kind="wait_decision",
            payload={"decision": decision, "actor": actor.user_id}))
        if decision == "reject":
            conn.execute(text(
                "UPDATE phase2.flow_run SET status='cancelled', updated_at=now() WHERE run_id=:r"),
                {"r": run_id})
    if decision == "approve":
        advance_run(db, config, run_id)
    return {"wait_id": wait_id, "status": new_status}
```

> 说明：同一事务内完成 `flow_run` 行锁、`flow_wait` 状态更新与 `run_event` 审计写入；提交后再 `advance_run` 触发后继。

```python
# backend/app/judgment_agent/runtime/dispatch.py
import json

from sqlalchemy import text

from judgment_agent.auth.context import Actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.runtime.engine import advance_run
from judgment_agent.runtime.waits import ConflictError, PermissionDenied


def register_reports(db: Db, config: AppConfig, *, run_id: str, wait_id: str,
                     reports: list[dict], actor: Actor) -> int:
    if actor.role != "operator":
        raise PermissionDenied("只读用户不能报到")
    with db.engine.begin() as conn:
        run = conn.execute(text(
            "SELECT tenant_id, snapshot, state FROM phase2.flow_run WHERE run_id=:r FOR UPDATE"),
            {"r": run_id}).mappings().first()
        if run is None or run["tenant_id"] != actor.tenant_id:
            raise PermissionDenied("运行不属于当前租户")
        wait = conn.execute(text(
            "SELECT status FROM phase2.flow_wait WHERE wait_id=:w AND run_id=:r FOR UPDATE"),
            {"w": wait_id, "r": run_id}).mappings().first()
        if wait is None or wait["status"] != "pending":
            raise ConflictError("等待点不存在或已处理")
        agents = set(run["snapshot"]["agents"])
        state = dict(run["state"] or {})
        existing = {r["analyst_id"]: r for r in state.get("reports", [])}
        for report in reports:
            if report.get("agent") not in agents or not report.get("analyst_id"):
                raise ConflictError(f"报到非法: {report!r}")
            existing[report["analyst_id"]] = report
        if not existing:
            return 0
        state["reports"] = list(existing.values())
        conn.execute(text(
            "UPDATE phase2.flow_run SET state=CAST(:s AS jsonb), updated_at=now() WHERE run_id=:r"),
            {"s": json.dumps(state, ensure_ascii=False), "r": run_id})
        conn.execute(text(
            "UPDATE phase2.flow_wait SET status='approved', decided_by=:by, decided_at=now() "
            "WHERE wait_id=:w"), {"by": actor.user_id, "w": wait_id})
    advance_run(db, config, run_id)  # collect_reports 完成后 plan_assignment → analyst_units 派发
    return len(existing)
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_waits_dispatch.py -q`（有隔离库时）→ 通过
```bash
git add backend/app/judgment_agent/auth/context.py backend/app/judgment_agent/runtime/waits.py backend/app/judgment_agent/runtime/dispatch.py backend/tests/test_waits_dispatch.py
git commit -m "feat: 增加人工等待恢复与报到后动态分派"
```

---

<!-- openspec-task: 5.6 -->
### Task 23: 恢复与 Worker runtime/recovery.py、runtime/worker.py

**Files:**
- Create: `backend/app/judgment_agent/runtime/recovery.py`
- Create: `backend/app/judgment_agent/runtime/worker.py`
- Test: `backend/tests/test_recovery_worker.py`

**Interfaces:**
- Consumes: `JobQueue`（Task 20）、`NodeExecutor`（Task 19）、`engine.on_job_done`（Task 21）、`BusinessHttpClient`/`DryRunSink`（Task 16/17）。
- Produces: `recovery.rerun_failed_units(db, config, run_id) -> list[str]`、`worker.run_once(db, config) -> int`、`worker.build_sink(db, config, run, client=None)`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_recovery_worker.py
from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.runtime.recovery import rerun_failed_units
from judgment_agent.runtime.worker import run_once


def test_worker_runs_a_queued_node_and_marks_run(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment")
    assert run_once(db, AppConfig()) == 1
    q = JobQueue(db, AppConfig().queue)
    with db.session_factory() as session:
        from sqlalchemy import select
        from judgment_agent.core.tables import flow_job
        rows = session.execute(select(flow_job).where(flow_job.c.run_id == run_id)).mappings().all()
    assert any(r["node_id"] == "classify" and r["status"] == "done" for r in rows)


def test_rerun_failed_units_keeps_idempotency_key(db):
    from sqlalchemy import text

    q = JobQueue(db, AppConfig().queue)
    q.enqueue(run_id="run-x", node_id="analyst_units", unit_key="v1:1:data_1",
              payload={}, idempotency_key="idem-1", max_attempts=1)
    job = q.claim()[0]
    q.fail(job.job_id, {"error": "boom"})
    units = rerun_failed_units(db, AppConfig(), "run-x")
    assert units == ["v1:1:data_1"]
    with db.engine.connect() as conn:
        key = conn.execute(text(
            "SELECT idempotency_key, status FROM phase2.flow_job WHERE job_id=:j"),
            {"j": job.job_id}).mappings().one()
    assert key["idempotency_key"] == "idem-1" and key["status"] == "queued"
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_recovery_worker.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# backend/app/judgment_agent/runtime/recovery.py
from sqlalchemy import text

from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db


def rerun_failed_units(db: Db, config: AppConfig, run_id: str) -> list[str]:
    with db.engine.begin() as conn:
        rows = conn.execute(text("""
            UPDATE phase2.flow_job SET status='queued', attempts=0, error=NULL, leased_until=NULL,
                updated_at=now()
            WHERE run_id=:r AND status='failed'
            RETURNING unit_key
        """), {"r": run_id}).scalars().all()
        conn.execute(text(
            "UPDATE phase2.flow_run SET status='running', updated_at=now() "
            "WHERE run_id=:r AND status='failed'"), {"r": run_id})
    return list(rows)
```

```python
# backend/app/judgment_agent/runtime/worker.py
import argparse
import json
from dataclasses import replace
from typing import Any

from sqlalchemy import text

from judgment_agent.core.config import AppConfig, load_config, require_env
from judgment_agent.core.db import Db, create_db
from judgment_agent.runtime.dryrun import DryRunSink
from judgment_agent.runtime.engine import on_job_done
from judgment_agent.runtime.executor import ExecutionContext, NodeExecutionError, NodeExecutor
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.tools.business_http import BusinessHttpClient, BusinessHttpError


def _client_for(config: AppConfig) -> BusinessHttpClient:
    base_url = require_env(config.business.base_url_env)
    token = require_env(config.business.token_env)
    return BusinessHttpClient(base_url, token, timeout=config.business.timeout_seconds)


def build_sink(db: Db, config: AppConfig, run: Any, client: Any = None) -> Any:
    inner = client or _client_for(config)
    if run["mode"] == "dry-run":
        return DryRunSink(inner, db, tenant_id=run["tenant_id"], run_id=run["run_id"])
    return inner


def run_once(db: Db, config: AppConfig, *, client: Any = None) -> int:
    queue = JobQueue(db, config.queue)
    jobs = queue.claim()
    for job in jobs:
        with db.engine.connect() as conn:
            run = conn.execute(text(
                "SELECT * FROM phase2.flow_run WHERE run_id=:r"), {"r": job.run_id}).mappings().first()
        if run is None:
            queue.fail(job.job_id, {"error": "run_not_found"})
            continue
        state = dict(run["state"] or {})
        ctx = ExecutionContext(
            run_id=run["run_id"], tenant_id=run["tenant_id"], user_id=run["user_id"],
            event_id=run["event_id"], mode=run["mode"], language=run["language"],
            scenario=state.get("scenario", "default"), snapshot=run["snapshot"], config=config,
            db=db, state=state, outputs=dict(state.get("outputs") or {}))
        graph = run["snapshot"]["graph"]
        node = next(n for n in graph["nodes"] if n["id"] == job.node_id)
        payload = dict(job.payload or {})
        payload.update({"baseline": (ctx.outputs.get("read_baseline") or {}).get("baseline"),
                        "task_version": job.task_version})
        try:
            sink = build_sink(db, config, run, client=client)
            result = NodeExecutor(ctx, sink).execute(node, payload)
        except (NodeExecutionError, BusinessHttpError, ValueError) as exc:
            queue.fail(job.job_id, {"error": type(exc).__name__, "message": str(exc)[:200]})
            continue
        queue.complete(job.job_id, result)
        on_job_done(db, config, job, result)
    return len(jobs)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    config = load_config()
    db = create_db(config)
    count = run_once(db, config)
    print(json.dumps({"processed": count}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_recovery_worker.py -q`（有隔离库时）→ 通过
```bash
git add backend/app/judgment_agent/runtime/recovery.py backend/app/judgment_agent/runtime/worker.py backend/tests/test_recovery_worker.py
git commit -m "feat: 增加失败单元重跑与 Worker 单步执行"
```

---

<!-- openspec-task: 6.1 -->
### Task 24: 演示 API 路由、身份上下文与 main.py 挂载

**Files:**
- Create: `backend/app/judgment_agent/api/__init__.py`、`backend/app/judgment_agent/api/routes.py`
- Modify: `backend/app/judgment_agent/auth/context.py`（追加 `resolve_actor`）
- Modify: `backend/app/judgment_agent/main.py`（`include_router`）
- Test: `backend/tests/test_api_routes.py`

**Interfaces:**
- Consumes: `start_run`（Task 21）、`submit_decision`（Task 22）、`register_reports`（Task 22）。
- Produces: `create_router(db, config) -> APIRouter`、`resolve_actor(user, token) -> Actor`；接口 `POST /demo/runs`、`GET /demo/runs/{run_id}`、`POST /demo/runs/{run_id}/waits/{wait_id}/decision`、`POST /demo/runs/{run_id}/reports`、`GET /demo/ui`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_api_routes.py
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from judgment_agent.api.routes import create_router
from judgment_agent.core.config import load_config
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.runtime.engine import start_run


@pytest.fixture
def api(db, monkeypatch):
    monkeypatch.setenv("DEMO_API_TOKEN", "tok-api")
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    app = FastAPI()
    app.include_router(create_router(db, load_config()))
    return TestClient(app)


H_OPS = {"X-Demo-User": "ops", "X-Demo-Token": "tok-api"}
H_VIEWER = {"X-Demo-User": "viewer", "X-Demo-Token": "tok-api"}
H_OTHER = {"X-Demo-User": "other", "X-Demo-Token": "tok-api"}


def test_start_and_query_run(api):
    created = api.post("/demo/runs", headers=H_OPS,
                       json={"event_id": "EVT-CORN-001", "flow_code": "corn-judgment"})
    assert created.status_code == 200
    run_id = created.json()["run_id"]
    detail = api.get(f"/demo/runs/{run_id}", headers=H_OPS)
    assert detail.status_code == 200 and detail.json()["run_id"] == run_id
    assert api.get(f"/demo/runs/{run_id}", headers=H_OTHER).status_code == 404


def test_viewer_cannot_resume(api, db):
    with db.session_factory() as session:
        run_id = start_run(db, load_config(), tenant_id=DEMO_TENANT, user_id="ops",
                           event_id="EVT-CORN-001", flow_code="corn-judgment",
                           scenario="low_confidence")
    from sqlalchemy import select
    from judgment_agent.core.tables import flow_wait
    with db.session_factory() as session:
        wait = session.execute(select(flow_wait).where(flow_wait.c.run_id == run_id)).mappings().first()
    if wait is None:
        pytest.skip("等待点尚未到达（需要 worker 驱动）")
    r = api.post(f"/demo/runs/{run_id}/waits/{wait['wait_id']}/decision", headers=H_VIEWER,
                 json={"decision": "approve"})
    assert r.status_code == 403
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_api_routes.py -q`
Expected: FAIL，模块不存在

- [ ] **Step 3: 实现**

```python
# 追加到 backend/app/judgment_agent/auth/context.py
import os

LOCAL_USERS = {
    "ops": {"tenant_id": "demo", "user_id": "ops", "role": "operator"},
    "viewer": {"tenant_id": "demo", "user_id": "viewer", "role": "viewer"},
    "other": {"tenant_id": "other", "user_id": "other", "role": "operator"},
}


def resolve_actor(user: str | None, token: str | None) -> "Actor":
    if token != os.environ.get("DEMO_API_TOKEN") or not user:
        raise PermissionError("本地演示令牌无效")
    record = LOCAL_USERS.get(user)
    if record is None:
        raise PermissionError("未知演示用户")
    return Actor(**record)
```

```python
# backend/app/judgment_agent/api/routes.py
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select, text

from judgment_agent.auth.context import Actor, resolve_actor
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.tables import flow_job, flow_run, flow_wait, run_event
from judgment_agent.runtime.dispatch import register_reports
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.waits import ConflictError, PermissionDenied, submit_decision

WEB_DIR = Path(__file__).resolve().parents[1] / "web"


def _actor(user: str | None, token: str | None) -> Actor:
    try:
        return resolve_actor(user, token)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail={"error": "unauthorized"}) from exc


def create_router(db: Db, config: AppConfig) -> APIRouter:
    router = APIRouter(prefix="/demo")

    @router.post("/runs")
    def create_run(body: dict, user: str | None = Header(default=None, alias="X-Demo-User"),
                   token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        event_id = body.get("event_id")
        if not event_id:
            raise HTTPException(status_code=422, detail={"error": "invalid_request"})
        try:
            run_id = start_run(db, config, tenant_id=actor.tenant_id, user_id=actor.user_id,
                               event_id=event_id, flow_code=body.get("flow_code", "corn-judgment"),
                               flow_version=body.get("flow_version"), mode=body.get("mode", "execute"),
                               scenario=body.get("scenario", "default"),
                               language=body.get("language", "zh"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"error": str(exc)}) from exc
        return {"run_id": run_id}

    @router.get("/runs/{run_id}")
    def get_run(run_id: str, user: str | None = Header(default=None, alias="X-Demo-User"),
                token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        with db.session_factory() as session:
            run = session.execute(select(flow_run).where(flow_run.c.run_id == run_id)).mappings().first()
            if run is None or run["tenant_id"] != actor.tenant_id:
                raise HTTPException(status_code=404, detail={"error": "run_not_found"})
            jobs = session.execute(select(flow_job).where(flow_job.c.run_id == run_id)).mappings().all()
            waits = session.execute(select(flow_wait).where(flow_wait.c.run_id == run_id)).mappings().all()
            events = session.execute(select(run_event).where(run_event.c.run_id == run_id)
                                     .order_by(run_event.c.event_id)).mappings().all()
        return {
            "run_id": run["run_id"], "status": run["status"], "mode": run["mode"],
            "language": run["language"], "handoff_status": run["handoff_status"],
            "flow_code": run["flow_code"], "flow_version": run["flow_version"],
            "snapshot_sha256": run["snapshot_sha256"], "state": run["state"],
            "jobs": [dict(j) for j in jobs], "waits": [dict(w) for w in waits],
            "events": [dict(e) for e in events],
        }

    @router.post("/runs/{run_id}/waits/{wait_id}/decision")
    def decide(run_id: str, wait_id: str, body: dict,
               user: str | None = Header(default=None, alias="X-Demo-User"),
               token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        try:
            return submit_decision(db, config, run_id=run_id, wait_id=wait_id,
                                   decision=body.get("decision", ""), actor=actor)
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail={"error": str(exc)}) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail={"error": str(exc)}) from exc

    @router.post("/runs/{run_id}/reports")
    def reports(run_id: str, body: dict,
                user: str | None = Header(default=None, alias="X-Demo-User"),
                token: str | None = Header(default=None, alias="X-Demo-Token")):
        actor = _actor(user, token)
        try:
            count = register_reports(db, config, run_id=run_id, wait_id=body.get("wait_id", ""),
                                     reports=body.get("reports", []), actor=actor)
        except PermissionDenied as exc:
            raise HTTPException(status_code=403, detail={"error": str(exc)}) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail={"error": str(exc)}) from exc
        return {"reports": count}

    @router.get("/ui", response_class=HTMLResponse)
    def ui():
        return (WEB_DIR / "index.html").read_text(encoding="utf-8")

    return router
```

```python
# backend/app/judgment_agent/main.py（保留原 AgentOS 挂载，仅追加路由）
"""仅供本地测试。未接入 UAP，不可对外开放。"""
from agno.os import AgentOS

from judgment_agent.api.routes import create_router
from judgment_agent.core.config import load_config
from judgment_agent.core.db import create_db, create_schema
from judgment_agent.workflows.inventory import workflow


def build_app():
    app = AgentOS(name="Judgment Demo", workflows=[workflow], telemetry=False).get_app()
    config = load_config()
    db = create_db(config)
    create_schema(db)
    app.include_router(create_router(db, config))
    return app


app = build_app()

if __name__ == "__main__":
    for stock in (300, -1):
        result = workflow.run(input={"stock": stock})
        print(stock, result.status, result.content)
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_api_routes.py -q`（有隔离库时）→ 通过
```bash
git add backend/app/judgment_agent/api backend/app/judgment_agent/auth/context.py backend/app/judgment_agent/main.py backend/tests/test_api_routes.py
git commit -m "feat: 增加演示 API 路由、本地身份上下文与路由挂载"
```

---

<!-- openspec-task: 6.2 -->
### Task 25: 本地演示页 web/index.html

**Files:**
- Create: `backend/app/judgment_agent/web/index.html`
- Test: `backend/tests/test_web_ui.py`

**Interfaces:**
- Consumes: `GET /demo/ui`、`/demo/runs*` 接口（Task 24）。
- Produces: 单文件页面，按 `run_id` 展示后端返回的状态，不推进状态。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_web_ui.py
from pathlib import Path

HTML = Path(__file__).resolve().parents[1] / "app" / "judgment_agent" / "web" / "index.html"


def test_page_is_backend_driven_and_has_required_labels():
    text = HTML.read_text(encoding="utf-8")
    for label in ("run_id", "handoff_status", "candidate", "branch_reason", "attempts",
                  "readback_diff", "dry_run_diff", "error"):
        assert label in text
    assert "fetch(" in text
    assert "setInterval" not in text  # 不用定时动画推进状态
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_web_ui.py -q`
Expected: FAIL，文件不存在

- [ ] **Step 3: 实现**

```html
<!-- backend/app/judgment_agent/web/index.html -->
<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>研判演示</title></head>
<body>
<h1>研判基座联调演示</h1>
<section>
  <label>事件 <input id="event_id" value="EVT-CORN-001"></label>
  <label>场景
    <select id="scenario"><option>default</option><option>unrelated</option><option>low_confidence</option></select>
  </label>
  <label>模式
    <select id="mode"><option>execute</option><option>dry-run</option></select>
  </label>
  <label>语言
    <select id="language"><option>zh</option><option>en</option></select>
  </label>
  <button id="start">启动</button>
</section>
<section>
  <label>run_id <input id="run_id"></label>
  <button id="load">刷新</button>
  <pre id="output"></pre>
</section>
<script>
const headers = {"Content-Type": "application/json", "X-Demo-User": "ops", "X-Demo-Token": "tok-api"};
document.getElementById("start").onclick = async () => {
  const body = {event_id: document.getElementById("event_id").value,
    flow_code: "corn-judgment", scenario: document.getElementById("scenario").value,
    mode: document.getElementById("mode").value, language: document.getElementById("language").value};
  const response = await fetch("/demo/runs", {method: "POST", headers, body: JSON.stringify(body)});
  const data = await response.json();
  document.getElementById("run_id").value = data.run_id || "";
  await load();
};
document.getElementById("load").onclick = load;
async function load() {
  const runId = document.getElementById("run_id").value;
  if (!runId) return;
  const response = await fetch(`/demo/runs/${runId}`, {headers});
  const run = await response.json();
  render(run);
}
function render(run) {
  const state = run.state || {};
  const outputs = state.outputs || {};
  const jobs = (run.jobs || []).map(j => ({node: j.node_id, unit: j.unit_key,
    attempts: j.attempts, status: j.status, error: j.error}));
  const waits = (run.waits || []).map(w => ({node: w.node_id, kind: w.kind, status: w.status}));
  const used = (run.events || []).filter(e => e.kind === "agent_node").map(e => e.payload);
  const doc = {run_id: run.run_id, status: run.status, handoff_status: run.handoff_status,
    mode: run.mode, language: run.language, snapshot_sha256: run.snapshot_sha256,
    jobs, waits, candidate: waitNodes(waits), branch_reason: outputs,
    used_tools: used.map(u => u.used_tools || []), mounted: used.map(u => u.mounted || null),
    readback_diff: state.readback_diff || null,
    dry_run_diff: run.mode === "dry-run" ? state.proposed_diff || outputs : null,
    error: run.status === "failed" ? jobs.filter(j => j.error) : []};
  document.getElementById("output").textContent = JSON.stringify(doc, null, 2);
}
function waitNodes(waits) { return waits.filter(w => w.status === "pending"); }
</script>
</body>
</html>
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_web_ui.py -q` → 通过
```bash
git add backend/app/judgment_agent/web/index.html backend/tests/test_web_ui.py
git commit -m "feat: 增加本地演示页并只渲染后端状态"
```

---

<!-- openspec-task: 7.1 -->
### Task 26: 场景 A 主链端到端测试

**Files:**
- Create: `backend/tests/test_pipeline_main_chain.py`
- Test: 同上（验收测试文件）

**Interfaces:**
- Consumes: 全部运行时（Task 14–23）。

- [ ] **Step 1: 写失败测试（脚本驱动主链，使用真实 worker 单步）**

```python
# backend/tests/test_pipeline_main_chain.py
import os

import pytest
from sqlalchemy import select
from sqlalchemy import create_engine

from judgment_agent.core.config import AppConfig, QueueConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo
from judgment_agent.core.tables import flow_run, flow_wait
from judgment_agent.runtime.worker import run_once
from judgment_agent.runtime.engine import start_run
from judgment_agent.runtime.dispatch import register_reports
from judgment_agent.auth.context import Actor

OPS = Actor(tenant_id="demo", user_id="ops", role="operator")


@pytest.fixture
def business_client(monkeypatch):
    dsn = os.environ.get("JUDGMENT_TEST_DSN")
    if not dsn:
        pytest.skip("需要 JUDGMENT_TEST_DSN 隔离测试库")
    from demo.business_service.store import init_db, seed_business
    from fastapi.testclient import TestClient
    from demo.business_service.app import create_app
    engine = create_engine(dsn)
    init_db(engine)
    seed_business(engine)
    monkeypatch.setenv("DEMO_BUSINESS_TOKENS",
                       '{"tok-demo": {"tenant_id": "demo", "user_id": "svc", "roles": ["business"]}}')

    class Adapter:
        """用 TestClient 模拟 BusinessHttpClient 的最小读取/写入接口。"""
        def __init__(self):
            self.c = TestClient(create_app(engine))
            self.write_requests = 0
            self.headers = {"Authorization": "Bearer tok-demo"}
        def read_event(self, event_id):
            return self.c.get(f"/demo/events/{event_id}", headers=self.headers).json()
        def read_baseline(self, *, task_id, event_id, business_version):
            if task_id and not task_id.startswith("dry-"):
                return self.c.get(f"/demo/tasks/{task_id}/inputs", headers=self.headers).json()
            return self.c.get(f"/demo/events/{event_id}/baseline", headers=self.headers).json()
        def read_baseline_preview(self, event_id, business_version="v1"):
            return self.c.get(f"/demo/events/{event_id}/baseline", headers=self.headers).json()
        def create_task(self, *, event_id, business_version):
            self.write_requests += 1
            return self.c.post("/demo/tasks", headers=self.headers,
                               json={"event_id": event_id, "business_version": business_version}).json()
        def write_analysis(self, *, task_id, business_version, unit_key, fields, idempotency_key):
            self.write_requests += 1
            return self.c.post("/demo/field-updates", headers=self.headers, json={
                "task_id": task_id, "business_version": business_version, "unit_key": unit_key,
                "fields": fields, "idempotency_key": idempotency_key}).json()
        def read_form(self, task_id, *, business_version):
            return self.c.get(f"/demo/tasks/{task_id}/form", headers=self.headers).json()
    yield Adapter()
    engine.dispose()


def test_scenario_a_main_chain(db, business_client):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment")
    # 驱动直到出现 collect_reports 等待点
    for _ in range(40):
        processed = run_once(db, AppConfig(), client=business_client)
        with db.session_factory() as session:
            waits = session.execute(select(flow_wait).where(flow_wait.c.run_id == run_id)).mappings().all()
        report_wait = next((w for w in waits if w["kind"] == "report" and w["status"] == "pending"), None)
        if report_wait:
            break
        if processed == 0 and business_client.write_requests:
            break
    assert report_wait is not None
    register_reports(db, AppConfig(), run_id=run_id, wait_id=report_wait["wait_id"],
                     reports=[{"analyst_id": "market_1", "agent": "market_analyst"},
                              {"analyst_id": "data_1", "agent": "data_analyst"}], actor=OPS)
    for _ in range(60):
        if run_once(db, AppConfig(), client=business_client) == 0:
            break
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] == "completed"
    assert run["handoff_status"] == "READY_FOR_REPORT"
    assert run["handoff_status"] != "published"
    assert run["state"]["outputs"].get("assemble_forms", {}).get("consistent") is True
    assert business_client.write_requests > 0
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_pipeline_main_chain.py -q`
Expected: FAIL（主链尚未接通）

- [ ] **Step 3: 实现（补通链路）**

按测试暴露的缺口补齐：`worker.run_once` 中 `payload["baseline"]` 传递、`assemble_forms` 读取 `plan_assignment` 输出、`analyst_units` fan-out 结果写入 `outputs`、`finalize_handoff` 设置 `handoff_status`。不新增测试之外的“兜底回退”。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_pipeline_main_chain.py -q`（有隔离库时）→ 通过
```bash
git add backend/tests/test_pipeline_main_chain.py
git commit -m "test: 增加场景 A 主链端到端验收"
```

---

<!-- openspec-task: 7.2 -->
### Task 27: 场景 B/C 测试（配置隔离、分支、试运行）

**Files:**
- Create: `backend/tests/test_scenarios_bc.py`

**Interfaces:**
- Consumes: 全部运行时（Task 14–23）。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_scenarios_bc.py
import copy
import json
import os

import pytest
from sqlalchemy import select

from judgment_agent.core.config import AppConfig
from judgment_agent.core.seed import DEMO_TENANT, seed_demo, publish_flow
from judgment_agent.core.seed_data import build_flow_v1_graph
from judgment_agent.core.tables import flow_definition, flow_run
from judgment_agent.core.snapshot import build_snapshot
from judgment_agent.core.flow_graph import FlowGraphError
from judgment_agent.runtime.engine import start_run, advance_run
from judgment_agent.runtime.queue import JobQueue
from judgment_agent.skills.resolver import SkillError, resolve_skill
from judgment_agent.validators.mapping import FieldError, check_write_fields
from judgment_agent.auth.context import Actor
from judgment_agent.runtime.waits import submit_decision


def test_publish_v2_new_run_uses_new_version_old_run_keeps_snapshot(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    old_run = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                        event_id="EVT-CORN-001", flow_code="corn-judgment")
    graph_v2 = copy.deepcopy(build_flow_v1_graph())
    for node in graph_v2["nodes"]:
        if node["id"] == "classifier":
            node["agent"] = "classifier"
    with db.session_factory() as session:
        v2 = publish_flow(session, tenant_id=DEMO_TENANT, flow_code="corn-judgment", graph=graph_v2)
        session.commit()
    new_run = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                        event_id="EVT-CORN-001", flow_code="corn-judgment")
    with db.session_factory() as session:
        runs = {r["run_id"]: r for r in session.execute(select(flow_run)).mappings().all()}
    assert runs[old_run]["flow_version"] == 1
    assert runs[new_run]["flow_version"] == v2 == 2
    assert runs[old_run]["snapshot"]["graph"] == build_flow_v1_graph()


def test_cross_tenant_or_bad_skill_or_field_rejected():
    with pytest.raises(SkillError):
        resolve_skill("../../etc/passwd")
    with pytest.raises(FieldError):
        check_write_fields({"summary": "ok", "table_name": "x"})


def test_unrelated_scenario_ends_without_judge(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment", scenario="unrelated")
    q = JobQueue(db, AppConfig().queue)
    from judgment_agent.runtime.engine import on_job_done
    while True:
        jobs = q.claim()
        if not jobs:
            break
        for job in jobs:
            result = {"related": False, "confidence": 90} if job.node_id == "classify" else {"path": []}
            q.complete(job.job_id, result)
            on_job_done(db, AppConfig(), job, result)
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] == "completed"
    assert "initial_judge" not in run["state"]["outputs"]


def test_low_confidence_reject_cancels(db):
    with db.session_factory() as session:
        seed_demo(session)
        session.commit()
    run_id = start_run(db, AppConfig(), tenant_id=DEMO_TENANT, user_id="ops",
                       event_id="EVT-CORN-001", flow_code="corn-judgment", scenario="low_confidence")
    q = JobQueue(db, AppConfig().queue)
    from judgment_agent.runtime.engine import on_job_done
    outputs = {"classify": {"related": True, "confidence": 40}, "graph_path": {"path": []},
               "initial_judge": {"related": True, "confidence": 40},
               "release_gate": {"decision": "needs_human"}}
    while True:
        jobs = q.claim()
        if not jobs:
            break
        for job in jobs:
            result = outputs.get(job.node_id, {"related": True, "confidence": 40})
            q.complete(job.job_id, result)
            on_job_done(db, AppConfig(), job, result)
    with db.session_factory() as session:
        from judgment_agent.core.tables import flow_wait
        wait = session.execute(select(flow_wait).where(flow_wait.c.run_id == run_id)).mappings().one()
    submit_decision(db, AppConfig(), run_id=run_id, wait_id=wait["wait_id"],
                    decision="reject", actor=Actor(tenant_id="demo", user_id="ops", role="operator"))
    with db.session_factory() as session:
        run = session.execute(select(flow_run).where(flow_run.c.run_id == run_id)).mappings().one()
    assert run["status"] == "cancelled"
```

- [ ] **Step 2: 运行确认失败（或暴露缺口）**

Run: `uv run --frozen pytest tests/test_scenarios_bc.py -q`
Expected: FAIL/部分失败 → 补齐对应实现；全部通过后进入 Step 3。

- [ ] **Step 3: 完成 dry-run 与无人报到用例**

在 `test_scenarios_bc.py` 追加：

```python
def test_dry_run_zero_writes_and_no_report_pause(db, business_client):
    ...
    # 用 BuildSink 包装 dry-run；断言 business_client.write_requests == 0，
    # 读到拟写差异 persisted=False；无报告时 wait 保持 pending，恢复不重跑上游
```

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_scenarios_bc.py -q`（有隔离库时）→ 全部通过
```bash
git add backend/tests/test_scenarios_bc.py
git commit -m "test: 增加场景 B/C 配置隔离、分支与试运行验收"
```

---

<!-- openspec-task: 7.3 -->
### Task 28: 场景 D 测试（第 12 单元恢复、并发上限 4、100 任务积压）

**Files:**
- Create: `backend/tests/test_scenarios_d.py`

**Interfaces:**
- Consumes: `JobQueue`（Task 20）、`recovery.rerun_failed_units`（Task 23）、时钟注入 `now`。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_scenarios_d.py
from datetime import datetime, timedelta, timezone

from judgment_agent.core.config import AppConfig, QueueConfig
from judgment_agent.runtime.queue import JobQueue


def _enqueue_many(q, count):
    for i in range(count):
        q.enqueue(run_id="run-load", node_id="analyst_units", unit_key=f"v1:1:a{i}",
                  payload={}, idempotency_key=f"idem-{i}", max_attempts=3)


def test_concurrency_cap_4_with_100_queued(db):
    q = JobQueue(db, QueueConfig(max_concurrent_units=4))
    _enqueue_many(q, 100)
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    claimed = q.claim(now=now)
    assert len(claimed) == 4
    assert q.claim(now=now) == []  # 已达上限
    # 逐步完成：每次至多 4 个并发，且 100 个最终都有终态
    done = 0
    while done < 100:
        for job in q.claim(now=now):
            assert q.complete(job.job_id, {"ok": True})
            done += 1
            if done == 100:
                break


def test_twelfth_unit_crash_after_commit_before_ack(db):
    q = JobQueue(db, QueueConfig(max_concurrent_units=4, lease_seconds=30))
    for i in range(12):
        q.enqueue(run_id="run-crash", node_id="analyst_units", unit_key=f"v1:1:a{i}",
                  payload={}, idempotency_key=f"idem-{i}", max_attempts=3)
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    processed = []
    while len(processed) < 11:
        for job in q.claim(now=now):
            if len(processed) < 11:
                q.complete(job.job_id, {"ok": True})
                processed.append(job.unit_key)
            else:
                twelveth = job  # 业务已提交，但未 ack（不调用 complete）
    assert len(set(processed)) == 11
    assert q.claim(now=now) == []  # 第 12 个仍占着 running 租约
    later = now + timedelta(seconds=31)
    reclaimed = q.claim(now=later)
    assert [j.unit_key for j in reclaimed] == [twelveth.unit_key]
    assert reclaimed[0].attempts == 2
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_scenarios_d.py -q`
Expected: FAIL（初次运行尚未实现或断言失败）

- [ ] **Step 3: 实现（修正队列/恢复直到测试通过）**

把 `test_twelfth_unit_crash_after_commit_before_ack` 补完：第 12 个重领后 `complete` 并验证重复通知幂等（再 `complete` 返回 False）；补 `pytest` 断言并发期间 `active_count <= 4`。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_scenarios_d.py -q`（有隔离库时）→ 通过
```bash
git add backend/tests/test_scenarios_d.py
git commit -m "test: 增加场景 D 并发上限与第 12 单元恢复验收"
```

---

<!-- openspec-task: 7.4 -->
### Task 29: 隐性约定回归测试

**Files:**
- Create: `backend/tests/test_implicit_contracts.py`

**Interfaces:**
- Consumes: `assemble_forms`/`release_decision`（Task 18）、`waits`（Task 22）、`api.routes`（Task 24）。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_implicit_contracts.py
import pytest

from judgment_agent.core.seed_data import build_flow_v1_graph
from judgment_agent.workflows.rules import RuleContext, RuleFailure, assemble_forms
from judgment_agent.validators.contracts import ContractError, validate_node_output
from judgment_agent.core.config import load_config


class Sink:
    def __init__(self, groups):
        self.groups = groups

    def read_form(self, task_id, *, business_version):
        return {"task_id": task_id, "business_version": business_version, "groups": self.groups}


def _ctx(groups):
    return RuleContext(run_id="r", tenant_id="demo", event_id="EVT-CORN-001", mode="execute",
                       language="zh", state={}, outputs={"ensure_task": {"task_id": "T1"},
                                                         "plan_assignment": {"units": [{"unit_key": "v1:1:a"}]}},
                       sink=Sink(groups))


def test_missing_or_bad_data_never_enters_draft():
    with pytest.raises(ContractError):
        validate_node_output("classification", '{"related": true}')
    with pytest.raises(RuleFailure):
        assemble_forms(_ctx({"event": {}, "snapshot": {}, "task": {}, "topics": {},
                             "analyst_plan": {}, "analyst_results": {},
                             "dispatch_log": [], "evaluation": []}), {})


def test_completed_is_not_published_semantics():
    graph = build_flow_v1_graph()
    names = {n.get("function") for n in graph["nodes"]}
    assert "publish" not in names and "handoff_finalize" not in names
    # finalize_handoff 返回 published=False；无发布接口
    assert "publish" not in load_config().model_dump()


def test_no_formal_publish_route():
    from demo.business_service.app import create_app
    routes = {getattr(r, "path", "") for r in create_app().routes}
    assert not any("publish" in path for path in routes)
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_implicit_contracts.py -q`
Expected: FAIL（初次）

- [ ] **Step 3: 实现/修订**

若测试失败于实现细节（例如 `create_app()` 无 DB 时启动会抛错），改为 `create_app(engine=None)` 不立即连库；保证无发布接口、`finalize_handoff` 返回 `published: False`、节点输出契约严格。

- [ ] **Step 4: 运行确认通过并提交**

Run: `uv run --frozen pytest tests/test_implicit_contracts.py -q` → 通过
```bash
git add backend/tests/test_implicit_contracts.py
git commit -m "test: 增加隐性约定回归用例"
```

---

<!-- openspec-task: 7.5 -->
### Task 30: 移除业务服务目录后核心可导入与全量校验

**Files:**
- Test: `backend/tests/test_core_import_without_demo.py`
- Verify: `backend/tests/` 全量 + ruff

**Interfaces:**
- Consumes: 全部实现。

- [ ] **Step 1: 写失败测试**

```python
# backend/tests/test_core_import_without_demo.py
import ast
import subprocess
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "app" / "judgment_agent"


def test_core_has_no_imports_from_demo_package():
    for path in CORE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("demo"), path
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("demo"):
                raise AssertionError(path)


def test_core_imports_without_repo_root_on_path():
    result = subprocess.run(
        [sys.executable, "-c", "import judgment_agent.runtime.engine, judgment_agent.main"],
        cwd=str(CORE.parent), capture_output=True, text=True,
        env={"PYTHONPATH": str(CORE.parent), "PATH": "", "JUDGMENT_DATABASE_DSN": "postgresql+psycopg://x@127.0.0.1:1/x"},
    )
    assert result.returncode == 0, result.stderr[-500:]
```

- [ ] **Step 2: 运行确认失败**

Run: `uv run --frozen pytest tests/test_core_import_without_demo.py -q`
Expected: FAIL（若有 demo 导入）或 PASS（若无）——失败则移除核心对 `demo` 的导入

- [ ] **Step 3: 修正核心依赖方向**

删除 `backend/app/judgment_agent/` 内任何 `from demo` / `import demo`；业务服务只能通过 HTTP 访问。

- [ ] **Step 4: 全量校验并提交**

```bash
cd backend
uv run --frozen ruff check app tests
uv run --frozen pytest -q
```
Expected: ruff 0 error；pytest 全通过（无 `JUDGMENT_TEST_DSN` 时 DB 用例明确 skip）
```bash
git add backend/tests/test_core_import_without_demo.py
git commit -m "test: 验证移除业务服务后核心包可导入并完成全量校验"
```
