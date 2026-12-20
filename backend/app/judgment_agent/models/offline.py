import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import Any

from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse


@dataclass
class OfflineModel(Model):
    """离线 Agno 模型：不联网、不读密钥，按 role 返回固定/合成 JSON 输出。"""

    id: str = "offline-mock"
    provider: str = "offline"
    role: str = "generic"
    outputs: dict[str, str] = field(default_factory=dict)

    def _content(self, messages: list[Message]) -> str:
        if self.outputs:
            if "default" in self.outputs:
                return self.outputs["default"]
            return json.dumps(self.outputs, ensure_ascii=False)
        return json.dumps({"role": self.role, "ok": True}, ensure_ascii=False)

    def invoke(self, messages: list[Message], assistant_message: Message,
               response_format: dict | type[Any] | None = None, tools=None,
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
        return {
            "summary": f"{role} 分析完成",
            "fields": {
                "topic_no": int(inputs.get("topic_no", 1)),
                "summary": f"{role} 到港量下降",
                "indicator_value": 2380,
                "indicator_unit": "吨",
                "source": "SYNTHETIC",
                "analyst_id": str(inputs.get("analyst_id", role)),
            },
            "evidence": ["indicator_query: C51=2380 吨 SYNTHETIC"],
        }
    if role in ("cross_analyst", "card_checker"):
        return {"decision": "pass", "reason": "八组表单一致"}
    return {"role": role, "ok": True}
