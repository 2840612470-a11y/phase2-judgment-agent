from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

SCHEMA = "phase2"
metadata = MetaData(schema=SCHEMA)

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
    ForeignKeyConstraint(["tenant_id", "capability_code"],
                         [capability.c.tenant_id, capability.c.code]),
)

orchestration = Table(
    "orchestration", metadata,
    Column("tenant_id", Text, primary_key=True),
    Column("flow_code", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column('format_version', SmallInteger, nullable=False, server_default=text('1')),
    Column('flow_name', Text),
    Column('published_at', DateTime(timezone=True)),
    Column('entry', Text),
    Column('edges', JSONB(none_as_null=True)),
    UniqueConstraint('tenant_id', 'flow_code', 'version', 'format_version', name='uq_flow_format'),
    CheckConstraint(
        "(format_version = 1 AND entry IS NOT NULL AND edges IS NOT NULL) OR "
        "(format_version = 2 AND entry IS NULL AND edges IS NULL AND "
        "jsonb_typeof(options) = 'object' AND NOT (options ? 'steps'))", name='ck_flow_format'),
    Column("options", JSONB, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'published'")),
    Column("sha256", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

orchestration_node = Table(
    'orchestration_node', metadata,
    Column('tenant_id', Text, primary_key=True),
    Column('flow_code', Text, primary_key=True),
    Column('version', Integer, primary_key=True),
    Column('node_code', Text, primary_key=True),
    Column('node_type', Text, nullable=False),
    Column('handler_key', Text),
    Column('position', Integer, nullable=False),
    Column('config', JSONB, nullable=False),
    Column('node_name', Text),
    Column('parent_code', Text),
    Column('slot', Text),
    Column('contract', JSONB),
    # An omitted slot belongs only to legacy graphs; the FK enforces agreement with the header.
    Column('format_version', SmallInteger, Computed('CASE WHEN slot IS NULL THEN 1 ELSE 2 END', persisted=True)),
    ForeignKeyConstraint(['tenant_id', 'flow_code', 'version', 'format_version'],
                         [orchestration.c.tenant_id, orchestration.c.flow_code, orchestration.c.version,
                          orchestration.c.format_version], name='fk_node_format'),
    ForeignKeyConstraint(['tenant_id', 'flow_code', 'version', 'parent_code'],
                         [f'{SCHEMA}.orchestration_node.{key}' for key in
                          ('tenant_id', 'flow_code', 'version', 'node_code')],
                         name='fk_node_parent', deferrable=True, initially='IMMEDIATE'),
    CheckConstraint(
        "(slot IS NULL AND parent_code IS NULL) OR (slot IS NOT NULL AND position > 0 "
        "AND handler_key IS NULL AND node_type IN ('Step','Steps','Condition','Router','Parallel','Loop') "
        "AND (contract IS NULL OR jsonb_typeof(contract) = 'object') "
        "AND ((parent_code IS NULL AND slot = 'steps') OR (parent_code IS NOT NULL "
        "AND parent_code <> node_code AND slot IN ('steps','else_steps','choices'))))",
        name='ck_node_format'),
    Index('uq_node_root', 'tenant_id', 'flow_code', 'version', 'position', unique=True,
          postgresql_where=text('parent_code IS NULL')),
    Index('uq_node_child', 'tenant_id', 'flow_code', 'version', 'parent_code', 'slot', 'position', unique=True,
          postgresql_where=text('parent_code IS NOT NULL')),
)

CONFIG_TABLES = (model, agent, agent_version, capability, capability_version, orchestration, orchestration_node)
for table in CONFIG_TABLES:
    table.append_column(Column('remark', Text))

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
