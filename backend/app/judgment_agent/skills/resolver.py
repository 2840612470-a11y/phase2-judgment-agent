import hashlib
import json
import re

from agno.skills import LocalSkills, Skills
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


def _package(key, root=None):
    base = (root or trusted_skills_root()).resolve(strict=True)
    if not isinstance(key, str) or not SKILL_KEY.fullmatch(key):
        raise SkillError('非法 Skill 目录键')
    folder = base / key

    def check(path):
        if (path.is_symlink() or path.is_junction() or not path.exists()
                or path.resolve() != path or not path.is_relative_to(base)):
            raise SkillError('Skill 路径缺失或重定向')

    check(folder)
    if not folder.is_dir():
        raise SkillError('Skill 目录缺失')
    files = {}
    for path in folder.iterdir():
        check(path)
        if path.name == 'references' and path.is_dir():
            for ref in path.iterdir():
                check(ref)
                if ref.suffix.lower() not in {'.md', '.txt'} or not ref.is_file() or ref.stat().st_nlink != 1:
                    raise SkillError('仅允许只读文本资料')
                files['references/' + ref.name] = ref.read_bytes()
        elif path.name == 'SKILL.md' and path.is_file() and path.stat().st_nlink == 1:
            files[path.name] = path.read_bytes()
        else:
            raise SkillError('Skill 含未授权文件或目录')
    if not files.get('SKILL.md', b'').strip():
        raise SkillError('Skill 说明缺失')
    manifest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return folder, digest, {name: data.decode('utf8') for name, data in files.items()}


def package_digest(key, *, root=None):
    return _package(key, root)[1]


class _ReadOnlySkills(Skills):
    def get_tools(self):
        return [tool for tool in super().get_tools()
                if tool.name in {'get_skill_instructions', 'get_skill_reference'}]

    def _get_skill_reference(self, skill_name: str, reference_path: str | None = None) -> str:
        content = self.material.get((skill_name, reference_path))
        if content is None:
            return json.dumps({'error': '未授权的参考资料'}, ensure_ascii=False)
        return json.dumps(dict(skill_name=skill_name, reference_path=reference_path,
                               content=content), ensure_ascii=False)

    def reload(self):
        raise SkillError('重新装配前须重新核验版本和授权')


def mount_skills(pins, *, allowed, root=None):
    if not pins:
        return None
    if not isinstance(allowed, (set, frozenset)) or set(pins) - allowed:
        raise SkillError('未授权的 Skill')
    loaders, material = [], {}
    for key, expected in pins.items():
        folder, actual, files = _package(key, root)
        if actual != expected:
            raise SkillError('Skill 包摘要不符')
        loaders.append(LocalSkills(str(folder)))
        for name, text in files.items():
            if name.startswith('references/'):
                material[key, name.removeprefix('references/')] = text
    skills = _ReadOnlySkills(loaders=loaders)
    if set(skills.get_skill_names()) != set(pins):
        raise SkillError('Skill 名称不符或重复')
    for key, expected in pins.items():
        skill = skills.get_skill(key)
        if (skill.scripts or skill.allowed_tools or not skill.instructions.strip()
                or Path(skill.source_path).name != key or package_digest(key, root=root) != expected):
            raise SkillError('Skill 有未授权依赖或内容发生变化')
    skills.material = material
    return skills
