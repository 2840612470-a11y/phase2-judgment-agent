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
    (outside / "SKILL.md").write_text("x", encoding="utf-8")
    try:
        (root / "evil" / "SKILL.md").symlink_to(outside / "SKILL.md")
    except OSError:
        pytest.skip("当前环境不允许创建符号链接")
    with pytest.raises(SkillError):
        resolve_skill("evil", root=root, allowed={"evil"})


def test_missing_skill_rejected(tmp_path):
    root = tmp_path / "skills"
    (root / "empty").mkdir(parents=True)
    with pytest.raises(SkillError):
        resolve_skill("empty", root=root, allowed={"empty"})


def test_read_only_mount(tmp_path):
    import json
    from judgment_agent.skills.resolver import package_digest, mount_skills
    folder = tmp_path / 'alpha'
    (folder / 'references').mkdir(parents=True)
    (folder / 'SKILL.md').write_text('---\nname: alpha\ndescription: Read material\n---\nRead it.', encoding='utf8')
    ref = folder / 'references' / 'guide.md'
    ref.write_text('approved', encoding='utf8')
    pins = {'alpha': package_digest('alpha', root=tmp_path)}
    skills = mount_skills(pins, allowed={'alpha'}, root=tmp_path)
    tools = {tool.name: tool.entrypoint for tool in skills.get_tools()}
    assert set(tools) == {'get_skill_instructions', 'get_skill_reference'}
    ref.write_text('changed', encoding='utf8')
    assert json.loads(tools['get_skill_reference']('alpha', 'guide.md'))['content'] == 'approved'
    assert 'error' in json.loads(tools['get_skill_reference']('alpha', '../SKILL.md'))
    with pytest.raises(SkillError):
        mount_skills(pins, allowed={'alpha'}, root=tmp_path)
    with pytest.raises(SkillError):
        mount_skills(pins, allowed=set(), root=tmp_path)
    (folder / 'scripts').mkdir()
    with pytest.raises(SkillError):
        package_digest('alpha', root=tmp_path)
