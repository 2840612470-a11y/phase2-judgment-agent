"""检查本次 MR 的新增记录、提交版本与归档规格，不扫描历史无关规范。"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import gate


def git(*args):
    return subprocess.check_output(['git', *args], cwd=gate.ROOT, text=True).strip()


def check(base):
    gate.require(re.fullmatch('[0-9a-f]{40,64}', base), '无有效 MR 基线')
    git('merge-base', '--is-ancestor', base, 'HEAD')
    records = (gate.HERE / 'records').relative_to(gate.ROOT).as_posix()
    paths = git('diff', '--no-renames', '--name-only', base, 'HEAD', '--', records).splitlines()
    gate.require(len(paths) == 1, '每个 MR 应新增一份独立 OPSX 记录')
    path = Path(paths[0])
    gate.require(path.parent == Path(records) and re.fullmatch(r'jf-[a-z0-9-]+\.jsonl', path.name), '记录文件名非法')
    gate.require(not git('ls-tree', base, '--', path.as_posix()), '不可覆写已合并记录')
    name = path.stem
    gate.main([name, 'check'])
    rows = [json.loads(line) for line in (gate.ROOT / path).read_text().splitlines()]
    prev = base
    passed = {}
    for row in rows:
        sha = row['commit']
        if sha != prev:
            git('merge-base', '--is-ancestor', prev, sha)
            prev = sha
        if row['action'] == 'pass':
            passed[row['stage']] = sha
    git('merge-base', '--is-ancestor', prev, 'HEAD')
    module = gate.HERE.parent.name
    implementation = ['.', ':(exclude)openspec/changes/**', ':(exclude)openspec/specs/**', ':(exclude)docs/superpowers/plans/**', ':(exclude)'+records+'/**']
    for sha in git('rev-list','--reverse',base+'..HEAD','--',*implementation).splitlines():
        prior = [json.loads(line) for line in git('show',sha+'^:'+path.as_posix()).splitlines()]
        gate.require(prior and rows[:len(prior)] == prior and gate.replay(prior)==('executing-plans',False), '实现提交前未完成六阶段或验收后变更')
    for stage in ('executing-plans', 'verify', 'archive'):
        git('diff', '--quiet', passed[stage], 'HEAD', '--', *implementation)
    git('diff', '--quiet', passed['archive'], 'HEAD', '--', '.', ':(exclude)' + records + '/**',
        ':(exclude)openspec/**')
    folder = next((gate.ROOT / 'openspec/changes/archive').glob('????-??-??-' + name))
    gate.require(not git('ls-tree', base, '--', folder.relative_to(gate.ROOT).as_posix()), '不能复用已有归档')
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(folder, Path(tmp) / 'openspec/changes' / name, symlinks=True)
        subprocess.run([shutil.which('openspec') or 'openspec', 'validate', name, '--type', 'change', '--strict', '--no-interactive'], cwd=tmp, check=True)


if __name__ == '__main__':
    try:
        check(sys.argv[1])
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError, IndexError) as exc:
        sys.exit(f'MR 检查失败: {exc}')
