"""Install with python3 -B .../commit_gate.py install. Scope: this Git worktree only."""
import json
import os
import subprocess as sp
import sys
from pathlib import Path
import gate
import pre_write as hook

git = hook.git
ops = gate.HERE.relative_to(gate.ROOT).as_posix()


def install():
    private = Path(git('rev-parse','--absolute-git-dir'))
    legacy = Path(git('rev-parse','--path-format=absolute','--git-common-dir'))/'hooks'
    target = private/'jf-hooks'
    active = Path(git('rev-parse','--path-format=absolute','--git-path','hooks'))
    gate.require(active in (legacy,target), '已有自定义钩子目录，需先人工整合')
    gate.require(not target.is_symlink(), '钩子目录不能为软链接')
    if not target.is_dir():
        target.mkdir(exist_ok=True)
    gate.require(not (target/'pre-commit').is_symlink(), '提交钩子不能为软链接')
    for p in legacy.glob('*'):
        if p.name != 'pre-commit' and not p.name.endswith('.sample') and not os.path.lexists(target/p.name):
            (target/p.name).symlink_to(p)
    entry = target/'pre-commit'
    body = ('#!/bin/sh\nset -eu\n'
            'if [ -f '+ops+'/commit_gate.py ]; then exec python3 -B '+ops+'/commit_gate.py; fi\n'
            'case "$(git branch --show-current)" in feature-jianfa-judgment|feat/jf-*|fix/jf-*|refactor/jf-*) echo "后端门禁缺失" >&2; exit 1;; esac\n'
            'original="$(git rev-parse --path-format=absolute --git-common-dir)/hooks/pre-commit"\n'
            'if [ -x "$original" ]; then exec "$original"; fi\n')
    if entry.exists():
        installed = entry.read_text()
        previous = body.replace('feature-jianfa-judgment', 'feature/jianfa-judgment')
        gate.require(installed in (body, previous),'已有其他提交钩子')
        if installed == previous:
            entry.write_text(body)
    else:
        entry.write_text(body)
    entry.chmod(0o755)
    config = private/'jf-hooks.config'
    git('config','--file',config.as_posix(),'core.hooksPath',target.as_posix())
    if active != target:
        git('config','--local',f'includeIf.gitdir:{private.as_posix()}.path',config.as_posix())
    gate.require(Path(git('rev-parse','--path-format=absolute','--git-path','hooks'))==target,'未启用')
    print('Installed:',entry)


def check():
    legacy = Path(git('rev-parse','--path-format=absolute','--git-common-dir'))/'hooks'
    original = legacy/'pre-commit'
    if os.access(original,os.X_OK):
        # Only adapt the known two-line company dispatcher for linked worktrees.
        dispatcher = b'if [ -e "$(pwd)/.git/hooks/pre-commit2" ]; then $(pwd)/.git/hooks/pre-commit2\nfi'
        if original.read_bytes().strip()==dispatcher and (legacy/'pre-commit2').is_file():
            original = legacy/'pre-commit2'
        if original.name=='pre-commit2' and b'/opt/.fileservice/commit/GitPreCommit' in original.read_bytes() and not Path('/opt/.fileservice/commit/GitPreCommit').exists():
            print('公司 GitPreCommit 未安装，公司扫描未执行',file=sys.stderr)
        elif original.read_bytes().startswith(b'#!'):
            sp.run([original],check=True)
        else:
            sp.run(['sh',original],check=True)
    raw = sp.check_output(['git','diff','--cached','--no-renames','--name-only','-z'],cwd=gate.ROOT)
    paths = [os.fsdecode(p) for p in raw.split(b'\0') if p]
    branch = git('branch','--show-current')
    name = branch.partition('/')[2]
    for p in paths:
        if not p:
            continue
        if p.startswith(ops+'/records/'):
            gate.require(p==f'{ops}/records/{name}.jsonl' and branch.startswith(('feat/jf-','fix/jf-','refactor/jf-')), '记录与分支不匹配')
            data = git('show',':'+p)
            if git('ls-tree','HEAD','--',p):
                old = git('show','HEAD:'+p)
                gate.require(data.startswith(old+'\n'),'记录只可追加')
            rows = [json.loads(line) for line in data.splitlines()]
            gate.replay(rows)
            gate.require(rows and rows[0]['actor']==git('config','user.email').lower(),'记录负责人不符')
        else:
            hook.check_path(p, branch)


if __name__=='__main__':
    try:
        mode = sys.argv[1:]
        if mode == ['install']:
            install()
        elif mode in (['auto'], ['status']):
            if not any(k in os.environ for k in ('CI','JENKINS_URL','GITLAB_CI','GITHUB_ACTIONS','BUILD_BUILDID')) and (gate.ROOT/'.git').exists():
                if mode == ['auto']:
                    install()
                branch = git('branch','--show-current')
                print('OPSX branch:',branch or 'detached HEAD')
                if branch.startswith(('feat/jf-', 'fix/jf-', 'refactor/jf-')):
                    gate.main([branch.split('/',1)[1], 'status'])
                else:
                    print('研判编码前请切换到独立需求分支')
        else:
            check()
    except Exception as e:
        sys.exit('OPSX 拒绝提交: '+str(e))
