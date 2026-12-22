"""研判服务 OPSX 留痕。仓库根目录运行 python3 backend/opsx/gate.py。
用法: gate.py <变更名> status | check。design/verify 由 approval.py 本人弹窗确认，其余阶段由 auto_check.py 自动检查留痕；旧记录只读兼容。
本人先 pass/fail 验证，再 approve/reject 自评；驳回后重新验证。变更已批内容时先 reopen 对应阶段。
每次写入前将待审产物提交到 Git，使用本人 Git 邮箱。记录文件也要提交。Git 邮箱只用于记录，不认证本人身份。
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STEPS = {
    'explore': '范围、需求编号、验收样例及未决项',
    'proposal': '提案、影响范围与不做事项',
    'specs': '正常、异常、权限和幂等场景',
    'design': '接口、数据模型、事务与回滚（本人确认）',
    'tasks': '任务到验收项的对应关系和责任人',
    'write-plan': '实现顺序、改动文件、测试命令',
    'executing-plans': '实现提交、任务完成情况与单测',
    'verify': '严格校验、模块测试及验收样例结果（本人验收）',
    'archive': '归档路径、规范同步与遗留项',
}
# 需要本人弹窗确认的阶段；其余阶段由 auto_check.py 自动检查后留痕。
MANUAL_STAGES = frozenset(('design', 'verify'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def replay(rows):
    steps = list(STEPS)
    owner = rows[0]['actor'] if rows else None
    index, pending = 0, False
    for r in rows:
        stage, action, actor = r['stage'], r['action'], r['actor']
        require(actor == actor.strip().lower() and '@' in actor, '需要 Git 邮箱')
        require(r['note'].strip() and r['evidence'].strip(), '缺结论或证据')
        require(re.fullmatch('[a-f0-9]{40,64}', r['commit']), '缺少提交版本')
        datetime.fromisoformat(r['time'])
        if action == 'reopen':
            require(actor == owner and steps.index(stage) <= index, '仅作者可退回已到达的阶段')
            index, pending = steps.index(stage), False
            continue
        require(index < len(steps) and steps[index] == stage, '阶段不符，请先查看 status')
        if action in ('pass', 'fail'):
            require(actor == owner and not pending, '仅作者可验证；已送审时先退回')
            pending = action == 'pass'
        else:
            require(action in ('approve', 'reject') and pending, '需先验证通过')
            require(actor == owner, '仅需求负责人本人可自评')
            if action == 'approve':
                index += 1
            pending = False
    return steps[index] if index < len(steps) else None, pending


def main(args):
    if not args or args == ['--help']:
        print(__doc__, *[f'{k}: {v}' for k, v in STEPS.items()], sep='\n')
        return
    name, *cmd = args
    require(re.fullmatch('[a-z][a-z0-9]*(-[a-z0-9]+)*', name), '变更名使用小写 kebab-case')
    path = HERE / 'records' / (name + '.jsonl')
    rows = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()] if path.exists() else []
    stage, pending = replay(rows)
    if cmd == ['check']:
        require(stage is None, f'流程未完成: {stage}')
        matches = list((ROOT / 'openspec/changes/archive').glob('????-??-??-' + name))
        require(len(matches) == 1 and not (ROOT / 'openspec/changes' / name).exists(), '缺失或重复归档')
        folder = matches[0]
        plans = [p for p in (ROOT / 'docs/superpowers/plans').glob(f'????-??-??-{name}*.md')
                 if re.fullmatch(re.escape(name) + r'(?:-tasks-\d+-\d+)?', p.stem[11:])]
        require(plans and all(p.read_text().strip() for p in plans), '缺少编码计划或内容为空')
        for doc in ('explore.md', 'proposal.md', 'design.md', 'tasks.md'):
            require((folder / doc).read_text().strip(), '归档产物为空: ' + doc)
        require(any(f.read_text().strip() for f in folder.glob('specs/*/spec.md')), '缺少规格')
        tasks = (folder / 'tasks.md').read_text()
        require(re.search(r'\[[xX]\]', tasks) and not re.search(r'\[\s\]', tasks), '任务未完成')
    elif cmd != ['status']:
        require(len(cmd) == 4, '参数不正确，请使用 --help')
        # Legacy fixture path: never allow it in a working checkout with gate.py.
        require(not (HERE/'gate.py').exists() or (ROOT/'SIMULATION_ONLY').is_file() and
                subprocess.check_output(['git','config','--local','user.email'],cwd=ROOT,text=True).strip()=='simulation@example.invalid' and
                not subprocess.check_output(['git','remote'],cwd=ROOT,text=True).strip(), '真实仓库请使用 approval.py 本人确认')
        def git(*params):
            return subprocess.check_output(['git', *params], cwd=ROOT, text=True).strip()
        row = dict(stage=cmd[0], action=cmd[1], note=cmd[2], evidence=cmd[3],
                   actor=git('config', 'user.email').lower(), commit=git('rev-parse', 'HEAD'),
                   time=datetime.now(timezone.utc).isoformat())
        stage, pending = replay(rows + [row])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf8') as out:
            out.write(json.dumps(row, ensure_ascii=False) + '\n')
    print(name, stage or '流程记录齐全', ('待评审' if pending else '待验证') if stage else '', STEPS.get(stage, ''))


if __name__ == '__main__':
    try:
        require(len(sys.argv) <= 2 or sys.argv[2:] in (['check'], ['status']), '不能直接写入决定，请使用 approval.py 本人确认')
        main(sys.argv[1:])
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit('OPSX 未通过: ' + str(exc))
