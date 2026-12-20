import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ContractError(ValueError):
    pass


class ClassificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    related: bool
    confidence: int = Field(ge=0, le=100)
    reason: str = ""


class InitialJudgeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    related: bool
    confidence: int = Field(ge=0, le=100)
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
