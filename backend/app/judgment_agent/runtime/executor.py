import asyncio
import json
from time import perf_counter

from judgment_agent.runtime.queue import make_idempotency_key
from dataclasses import dataclass, field
from typing import Any

from judgment_agent.agents.factory import build_agent, describe_mounts
from judgment_agent.core.config import AppConfig
from judgment_agent.core.db import Db
from judgment_agent.core.snapshot import agent_spec
from judgment_agent.models.offline import offline_output
from judgment_agent.observability.events import emit_event
from judgment_agent.validators.contracts import ContractError, validate_node_output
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


def _parse_free(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {"content": str(raw)[:500]}
    if isinstance(parsed, dict):
        return parsed
    return {"content": parsed}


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
            result = func(rule_ctx, node.get("params") or {})
        except (RuleFailure, ValueError) as exc:
            raise NodeExecutionError(str(exc)) from exc
        self._emit(node, payload, kind="function_node",
                   data={'function':name, 'output':result, 'input':{'event_id':self.ctx.event_id,
                         'upstream':payload.get('upstream',{}), 'params':node.get('params',{})}})
        return result

    def execute_agent_node(self, node: dict, payload: dict) -> dict:
        agent_code = payload.get("agent") or node.get("agent")
        if not agent_code:
            raise NodeExecutionError("AGENT 节点缺少 agent")
        try:
            spec = agent_spec(self.ctx.snapshot, agent_code)
        except Exception as exc:
            raise NodeExecutionError(str(exc)) from exc
        if node.get('id') in ('revise_card', 'recheck_card'):
            extra = {k: self.ctx.outputs[k] for k in ('assemble_forms', 'cross_review', 'check_card') if k in self.ctx.outputs}
            payload = dict(payload, upstream={**extra, **payload.get('upstream', {})})
        self._emit(node, payload, kind='agent_started', data={
            'agent': agent_code, 'model': spec['model']['model_id'],
            'input': {k: v for k, v in payload.items() if k != 'idempotency_key'}})
        model_outputs: dict[str, str] = {}
        if spec["model"]["provider"] == "offline":
            planned = offline_output(agent_code, scenario=self.ctx.scenario, inputs=payload)
            model_outputs = {"default": json.dumps(planned, ensure_ascii=False)}
        from judgment_agent.models.maas import runtime_model
        runtime_spec = dict(spec, model=runtime_model(self.ctx.db, self.ctx.tenant_id, spec['model']))
        if spec['model']['provider'] == 'aliyun_maas':
            from judgment_agent.validators.contracts import CONTRACTS
            schema = CONTRACTS.get(AGENT_CONTRACTS.get(agent_code))
            instructions = '仅输出一个 JSON 对象，不要 Markdown。缺少证据请说明，不得编造。'
            if schema:
                instructions += json.dumps(schema.model_json_schema(), ensure_ascii=False)
            if agent_code == 'topic_splitter':
                instructions += '每题必须包含正整数 topic_no（从1连续编号）和字符串 question，最多3题。'
            if agent_code in ('market_analyst', 'data_analyst'):
                instructions += 'fields 只填 topic_no（整数）、analyst_id（字符串），严格沿用输入值，另填 summary（字符串）。'
            if self.ctx.mode == 'dry-run':
                instructions += '这是合成样例试运行，禁止用于正式发布。明确区分样例事实、条件推断和缺失证据。'
                if agent_code == 'topic_splitter' and payload.get('baseline', {}).get('sample'):
                    instructions += '仅基于给定的单期样例快照拆题：本期观测量与单位、环比变化及方向、与事件描述的一致性。不得要求快照未覆盖的时间序列或预测。'
                if agent_code == 'cross_analyst':
                    instructions += '输出完整判断卡：事件、分题结论、各方证据、分歧及处理、局限、待核实项。改卡时依据原卡和核对意见逐项修订，不得复制核对结论。'
                if agent_code == 'card_checker':
                    instructions += '核对最新判断卡的证据、单位、逻辑、冲突处理及模拟标识；缺陷未解决则 revise 并逐项指出。复核时以 revise_card 为检查对象。'
            runtime_spec['instructions'] = spec['instructions'] + '\n' + instructions
        http_reads = []
        extra = {}
        if any(cap.get('kind') == 'http' for cap in spec.get('capabilities', [])):
            extra = dict(event_id=self.ctx.event_id, http_reads=http_reads, http_get=self.sink.http_get)
        agent = build_agent(runtime_spec, extra=extra, tenant_id=self.ctx.tenant_id, user_id=self.ctx.user_id,
                            run_id=self.ctx.run_id, config=self.ctx.config,
                            grants=frozenset(), role=agent_code, outputs=model_outputs)
        try:
            started = perf_counter()
            async def invoke():
                return await agent.arun(json.dumps(payload, ensure_ascii=False))
            run = asyncio.run(invoke())
            elapsed_ms = round((perf_counter() - started) * 1000)
        except Exception as exc:
            raise NodeExecutionError(f"Agent 执行失败: {type(exc).__name__}") from exc
        contract = AGENT_CONTRACTS.get(agent_code)
        raw = run.content
        status = getattr(run, 'status', None)
        if str(getattr(status, 'value', status)).lower() in ('error', 'failed'):
            if 'developer is not one of' in str(raw):
                raise NodeExecutionError('模型接口不支持 developer 消息角色，请使用 system')
            raise NodeExecutionError('模型调用失败，未获得有效输出，请检查模型服务日志')
        if spec['model']['provider'] == 'aliyun_maas' and isinstance(raw, str):
            import re
            fenced = re.fullmatch(r'```(?:json)?\s*(\{.*\})\s*```', raw.strip(), re.I | re.S)
            if fenced:
                raw = fenced.group(1)
            if not contract:
                try:
                    raw = json.loads(raw)
                except ValueError as exc:
                    raise NodeExecutionError('模型未返回有效 JSON 对象') from exc
                if not isinstance(raw, dict):
                    raise NodeExecutionError('模型输出不是对象')
        if contract:
            try:
                result = validate_node_output(contract, raw)
            except ContractError as exc:
                raise NodeExecutionError(str(exc)) from exc
        else:
            result = _parse_free(raw)
        used_tools = [tool.tool_name for tool in (getattr(run, "tools", None) or [])]
        self._emit(node, payload, kind="agent_node", data={
            "agent": agent_code, "mounted": describe_mounts(spec), "used_tools": used_tools,
            "validated_contract": contract or None, "http_reads": http_reads,
            "input": {k: v for k, v in payload.items() if k != 'idempotency_key'},
            "model": spec["model"]["model_id"], "output": result, "agent_ms": elapsed_ms,
            "total_tokens": getattr(getattr(run, 'metrics', None), 'total_tokens', None),
        })
        if contract == "analysis":
            result = self._write_and_verify(node, payload, result)
        return result

    def _write_and_verify(self, node: dict, payload: dict, result: dict) -> dict:
        task = self.ctx.outputs.get("ensure_task") or {}
        task_id = task.get("task_id")
        if not task_id:
            raise NodeExecutionError("缺少任务编号，无法回填")
        unit_key = payload.get("unit_key") or f"{node.get('id')}:{payload.get('analyst_id')}"
        business_version = task.get("business_version", "v1")
        idempotency_key = payload.get('idempotency_key') or make_idempotency_key(
            self.ctx.tenant_id, business_version, unit_key, event_id=self.ctx.event_id,
            task_id=task_id, node_id=node['id'])
        receipt = self.sink.write_analysis(
            task_id=task_id, business_version=business_version, unit_key=unit_key,
            fields=result["fields"], idempotency_key=idempotency_key)
        verified = self.sink.verify_write(
            task_id=task_id, business_version=business_version, unit_key=unit_key,
            expected_fields=result["fields"])
        if not verified:
            raise NodeExecutionError("独立回读不一致")
        enriched = dict(result)
        enriched["receipt"] = {"receipt_id": receipt.get("receipt_id"),
                               "persisted": receipt.get("persisted", True)}
        return enriched

    def _emit(self, node: dict, payload: dict, *, kind: str, data: dict) -> None:
        with self.ctx.db.session_factory() as session:
            emit_event(session, run_id=self.ctx.run_id, node_id=node.get("id"),
                       unit_key=payload.get("unit_key"), kind=kind, payload=data)
            session.commit()
