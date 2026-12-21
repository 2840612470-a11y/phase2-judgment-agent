from copy import deepcopy

from agno.registry import Registry
from agno.workflow import Workflow

from judgment_agent.core.flow_graph import FlowGraphError
from judgment_agent.core.snapshot import snapshot_digest


def assemble_native(snapshot, expected_digest, key, registry: Registry, db=None) -> Workflow:
    frozen = deepcopy(snapshot)
    if frozen['key'] != key or snapshot_digest(frozen) != expected_digest:
        raise FlowGraphError('流程身份或快照摘要不匹配')
    return Workflow.from_dict({
        'id': expected_digest, 'name': key['flow_code'], 'steps': frozen['steps'],
        'telemetry': False, **frozen['options'],
    }, registry=registry, strict=True, db=db)
