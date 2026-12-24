"""Claude Code PreToolUse. Exit 2 denies a write, exit 0 retains normal permission checks."""
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import gate

ROOT = gate.ROOT
MODULE = gate.HERE.parent.name


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()


def check_ready():
    branch = git('branch', '--show-current')
    match = re.fullmatch(r'(?:feat|fix|refactor)/(jf-[a-z0-9]+(?:-[a-z0-9]+)*)', branch)
    gate.require(match, '请先创建独立分支 feat/jf-需求名，并执行 openspec new change jf-需求名')
    name = match[1]
    record = gate.HERE / 'records' / (name + '.jsonl')
    gate.require(record.is_file(), f'{name}: 请从 explore 开始，尚无验证记录')
    rows = [json.loads(line) for line in record.read_text().splitlines()]
    stage, pending = gate.replay(rows)
    gate.require(stage == 'executing-plans' and not pending,
                 f'{name}: {stage or "已归档"} {"待自评" if pending else "未开放编码"}；修改已验实现须先 reopen')
    gate.require(rows[0]['actor'] == git('config','user.email').lower(), '需求负责人不一致')
    git('merge-base','--is-ancestor', rows[-1]['commit'], 'HEAD')
    gate.require(git('show', 'HEAD:' + record.relative_to(ROOT).as_posix()) == record.read_text().strip(),
                 '请先单独提交前六阶段记录')
    change = ROOT / 'openspec/changes' / name
    plans = [p for p in (ROOT/'docs/superpowers/plans').glob(f'????-??-??-{name}*.md')
             if re.fullmatch(re.escape(name)+r'(?:-tasks-\d+-\d+)?', p.stem[11:])]
    specs = list(change.glob('specs/*/spec.md'))
    gate.require(plans and specs, '缺少计划或规格')
    for path in plans + specs + [change/(doc+'.md') for doc in ('explore','proposal','design','tasks')]:
        rel = path.relative_to(ROOT).as_posix()
        content = git('show','HEAD:'+rel)
        gate.require(content and (path.name == 'tasks.md' or content == path.read_text().strip()), '产物缺失或未提交: '+rel)


MAINTENANCE_BRANCH = 'feature-jianfa-judgment'
RULE_FILES = {'AGENTS.md','CLAUDE.md','backend/AGENTS.md','backend/CLAUDE.md','.claude/settings.json','.gitlab-ci.yml'}
# 门禁实现与规则文档仅允许在维护分支修改；业务分支一律禁止。
def scoped(branch):
    return branch == MAINTENANCE_BRANCH or branch.startswith(('feat/jf-', 'fix/jf-', 'refactor/jf-'))


def check_path(rel, branch):
    if rel.startswith(MODULE+'/opsx/') or rel in RULE_FILES:
        if rel.startswith(MODULE+'/opsx/records/'):
            gate.require(False, '记录文件不可手工改动')
        gate.require(branch == MAINTENANCE_BRANCH, '门禁实现与规则文档仅允许在维护分支 '
                     + MAINTENANCE_BRANCH + ' 修改')
        return
    if not rel.startswith((MODULE+'/', 'openspec/', 'docs/superpowers/plans/')):
        if scoped(branch):
            check_ready()
        return
    match = re.fullmatch(r'(?:feat|fix|refactor)/(jf-[a-z0-9]+(?:-[a-z0-9]+)*)', branch)
    gate.require(match, '请从建发基线创建独立需求分支')
    name = match[1]
    local = rel
    if local.startswith('openspec/changes/'):
        gate.require(re.fullmatch(r'openspec/changes/(?:archive/\d{4}-\d\d-\d\d-)?'+name+r'/(?:.+\.md|\.openspec\.yaml)',local), '仅允许本需求文档')
    elif local.startswith('openspec/specs/') and local.endswith('/spec.md'):
        return
    elif local.startswith('docs/superpowers/plans/'):
        gate.require(re.fullmatch(r'docs/superpowers/plans/\d{4}-\d\d-\d\d-'+name+r'(?:-tasks-\d+-\d+)?\.md',local), '计划不属于当前需求')
    else:
        check_ready()


GIT_MUTATING = re.compile(
    r'\bgit\b[^;&|\n]*\b(?:add|commit|push|checkout|switch|reset|rebase|merge|cherry-pick|revert|restore|stash|clean|apply|mv|rm|update-ref)\b')
GATE_SCRIPTS = frozenset({'approval.py', 'auto_check.py', 'check_mr.py', 'commit_gate.py', 'gate.py', 'pre_write.py'})
GATE_MODULES = frozenset(name for stem in (s[:-3] for s in GATE_SCRIPTS)
                         for name in (stem, 'opsx.' + stem, 'backend.opsx.' + stem))
PYTHON = re.compile(r'(?:python(?:3(?:\.\d+)?)?|py)(?:\.exe)?')
SEPARATORS = frozenset({';', '&&', '||', '|', '&'})


def _simple_commands(cmd):
    lexer = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    commands, current = [], []
    for token in lexer:
        if token in SEPARATORS:
            if current:
                commands.append(current)
            current = []
        else:
            current.append(token)
    if current:
        commands.append(current)
    return commands


def _runs_gate(words):
    while words and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*=.*', words[0]):
        words = words[1:]
    if not words:
        return False
    if PYTHON.fullmatch(Path(words[0]).name.lower()):
        rest = words[1:]
        while rest and rest[0].startswith('-'):
            if rest[0] == '-c':
                return False
            if rest[0] == '-m':
                return len(rest) > 1 and rest[1] in GATE_MODULES
            rest = rest[1:]
        script = next((w for w in rest if w.endswith('.py')), None)
        return script is not None and Path(script).name in GATE_SCRIPTS
    return words[0].endswith('.py') and Path(words[0]).name in GATE_SCRIPTS


def invokes_gate_script(cmd):
    """仅当命令实际执行门禁入口脚本时命中；读取或运行门禁测试不命中。"""
    try:
        return any(_runs_gate(words) for words in _simple_commands(cmd))
    except ValueError:
        return True


def bash_needs_review(cmd, cwd):
    """仅执行门禁入口脚本、位于门禁目录或改写 Git 状态时要求本人确认。"""
    return cwd.is_relative_to(gate.HERE) or invokes_gate_script(cmd) or bool(GIT_MUTATING.search(cmd))


def check(event):
    data = event['tool_input']
    cwd = Path(event['cwd']).resolve()
    if event['tool_name'] == 'Bash':
        if bash_needs_review(data['command'], cwd):
            print(json.dumps({'hookSpecificOutput':{'hookEventName':'PreToolUse','permissionDecision':'ask',
                'permissionDecisionReason':'研判命令请核对；禁止用 Shell 绕开 OPSX 编辑限制或替本人签字。'}}))
        return
    raw = data.get('file_path') or data.get('notebook_path')
    gate.require(raw, '缺少写入路径')
    path = cwd / raw
    branch = git('branch','--show-current')
    for target in {Path(os.path.abspath(path)), path.resolve()}:
        if target.is_relative_to(ROOT):
            check_path(target.relative_to(ROOT).as_posix(),branch)
        else:
            gate.require(not scoped(branch), '禁止从建发分支写出仓库')


if __name__ == '__main__':
    try:
        check(json.load(sys.stdin))
    except Exception as error:
        print('OPSX 拒绝写入:', error, file=sys.stderr)
        sys.exit(2)
