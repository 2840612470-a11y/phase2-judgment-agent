"""Immutable limits resolved before workflow admission; no domain-specific stages here."""
from pydantic import BaseModel, ConfigDict, Field


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra='forbid')

    max_model_calls: int = Field(default=5, ge=1)
    max_tool_calls: int = Field(default=10, ge=0)
    max_steps: int = Field(default=30, ge=1, le=100)
    step_timeout_seconds: int = Field(default=120, ge=30, le=600)
    max_retries: int = Field(default=2, ge=0, le=5)

    @classmethod
    def resolve(cls, module, stage, *, fixed, ceilings):
        values = {}
        origins = dict.fromkeys(cls.model_fields, 'default')
        for source, layer in [('module', module), ('stage', stage), ('fixed', fixed)]:
            if not isinstance(layer, dict):
                raise ValueError('策略必须为对象')
            cls.model_validate(layer)
            for key, value in layer.items():
                if source == 'stage' and key in fixed and value != fixed[key]:
                    raise ValueError(f'{key} 与阶段固定约束冲突')
                values[key] = value
                origins[key] = source
        result = cls.model_validate(values)
        for key, maximum in ceilings.items():
            if key not in origins or type(maximum) is not int or getattr(result, key) > maximum:
                raise ValueError(f'{key} 部署限制无效或超限')
        return result, tuple(sorted(origins.items()))
