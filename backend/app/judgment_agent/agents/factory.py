from typing import Any

from agno.agent import Agent

from judgment_agent.core.config import AppConfig
from judgment_agent.models.registry import build_model
from judgment_agent.skills.resolver import SkillError, mount_skills
from judgment_agent.tools.registry import TOOL_BUILDERS, ToolBuildContext, ToolConfigError


def describe_mounts(spec: dict) -> dict:
    return {
        "model": {"code": spec["model"]["code"], "version": spec["model"]["version"],
                  "provider": spec["model"]["provider"], "model_id": spec["model"]["model_id"]},
        "skills": list(spec.get("skills", [])),
        "capabilities": [{"code": c["code"], "version": c["version"]}
                         for c in spec.get("capabilities", [])],
    }


def build_capability_tools(capabilities: list[dict], ctx: ToolBuildContext) -> list[Any]:
    tools: list[Any] = []
    for cap in capabilities:
        if cap.get('kind') == 'http':
            from judgment_agent.tools.registry import build_http_tool
            tools.append(build_http_tool(ctx, cap))
            continue
        builder = TOOL_BUILDERS.get(cap["code"])
        if builder is None:
            raise ToolConfigError(f"未注册能力: {cap['code']}")
        tools.extend(builder(ctx, cap.get("config") or {}))
    return tools


def build_agent(
    spec: dict, *, tenant_id: str, user_id: str, run_id: str, config: AppConfig,
    grants: frozenset[str], role: str, outputs: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None, allowed_skills: frozenset[str] | None = None,
) -> Agent:
    keys = spec.get('skills', [])
    pins = spec.get('skill_digests', {})
    if len(keys) != len(pins) or set(keys) != set(pins):
        raise SkillError('Skill 清单与冻结摘要不符')
    # Legacy offline fixtures have no live grant provider. Never self-grant online.
    if allowed_skills is None and spec['model']['provider'] == 'offline':
        allowed_skills = frozenset(keys)
    skills = mount_skills(pins, allowed=allowed_skills)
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
        skills=skills,
        tools=tools or None,
        telemetry=False,
    )
