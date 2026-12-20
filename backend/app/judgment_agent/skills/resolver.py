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
    resolved_md = skill_md.resolve()
    if not resolved_md.is_relative_to(base) or resolved_md == base:
        raise SkillError(f"Skill 文件越界: {key}")
    if not resolved_md.is_file() or not resolved_md.read_text(encoding="utf-8").strip():
        raise SkillError(f"Skill 缺失: {key}")
    return target
