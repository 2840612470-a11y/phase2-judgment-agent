"""Three-commit flow: staged evidence, three commits total, check_mr passes."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import approval
import check_mr
import gate


class ThreeCommitFlow(unittest.TestCase):
    def test_three_commits(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            phase = root
            ops = root/'backend/opsx'
            shutil.copytree(Path(__file__).parent, ops, ignore=shutil.ignore_patterns('records','__pycache__'))
            (phase/'openspec').mkdir()
            shutil.copyfile(Path(__file__).parents[2]/'openspec/config.yaml', phase/'openspec/config.yaml')
            with patch.object(gate,'ROOT',root), patch.object(gate,'HERE',ops), patch.object(approval,'confirm',return_value=True):
                self.exercise(root, phase, ops)

    def exercise(self, root, phase, ops):
        def run(*args, cwd=root, blocked=None, data=None):
            p = subprocess.run(args, cwd=cwd, text=True, input=data, capture_output=True)
            if blocked:
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(blocked, p.stderr)
            else:
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            return p.stdout.strip()

        def write(path, content='fixture'):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content + '\n')

        def edit(path, blocked=None):
            event = dict(cwd=str(root), tool_name='Edit', tool_input={'file_path': str(path)})
            run(sys.executable, '-B', ops/'pre_write.py', data=json.dumps(event), blocked=blocked)

        def staged():
            run('git', 'add', '-A')

        def commit(message, blocked=None):
            run('git', 'commit', '-qm', message, blocked=blocked)

        name = 'jf-demo'
        run('git', 'init', '-q', '-b', 'feature-jianfa-judgment')
        run('git', 'config', 'core.autocrlf', 'false')
        run('git', 'config', 'user.email', 'fixture@example.invalid')
        run('git', 'config', 'user.name', 'Fixture')
        old = root/'backend/app/gateway/demo.py'
        write(old)
        staged()
        commit('fixture')
        base = approval.git('rev-parse', 'HEAD')
        for _ in range(2):
            run(sys.executable, '-B', ops/'commit_gate.py', 'install')
        run('git', 'switch', '-qc', 'feat/' + name)
        run(shutil.which('openspec'), 'new', 'change', name, cwd=phase)
        folder = phase/'openspec/changes'/name
        plan = phase/'docs/superpowers/plans/2026-12-17-jf-demo.md'
        spec = '## ADDED Requirements\n\n### Requirement: Isolation\nThe system SHALL isolate files.\n\n#### Scenario: New file\n- **WHEN** a file is created\n- **THEN** it stays isolated.'
        write(folder/'explore.md', 'Scope and examples')
        write(folder/'proposal.md', '## Why\nIsolation\n\n## What Changes\n- Separate files')
        write(folder/'specs/demo/spec.md', spec)
        write(folder/'design.md', 'Design')
        write(folder/'tasks.md', '- [ ] 1. Demonstrate isolation')
        write(plan, 'Plan')
        staged()
        head = approval.git('rev-parse', 'HEAD')
        docs = {'explore': folder/'explore.md', 'proposal': folder/'proposal.md', 'specs': folder/'specs/demo/spec.md',
                'design': folder/'design.md', 'tasks': folder/'tasks.md', 'write-plan': plan}
        for i, stage in enumerate(list(gate.STEPS)[:6]):
            ev = docs[stage].relative_to(root).as_posix()
            with contextlib.redirect_stdout(io.StringIO()):
                if stage in gate.MANUAL_STAGES:
                    approval.apply(name, stage, ev, '验证通过，评审通过，已核对隔离样例', 'Local', f'fixture-{i}', head)
                else:
                    approval.apply(name, stage, ev, '自动检查：证据已提交', 'Local', f'fixture-{i}', head, True)
        staged()
        commit('设计与任务文档')          # C1
        src = root/'backend/app/multi_agent/demo.py'
        edit(src)
        write(src, 'sample = True')
        write(folder/'tasks.md', '- [x] 1. Demonstrate isolation')
        edit(old)
        write(old, 'changed = True')
        staged()
        commit('代码实施')                # C2
        head = approval.git('rev-parse', 'HEAD')
        with contextlib.redirect_stdout(io.StringIO()):
            approval.apply(name, 'executing-plans', (folder/'tasks.md').relative_to(root).as_posix(), '自动检查：证据已提交', 'Local', 'fixture-6', head, True)
        write(folder/'verify.md', 'Verified')
        staged()
        with contextlib.redirect_stdout(io.StringIO()):
            approval.apply(name, 'verify', (folder/'verify.md').relative_to(root).as_posix(), '验证通过，评审通过，已核对隔离样例', 'Local', 'fixture-7', head)
        run(shutil.which('openspec'), 'archive', name, '--yes', cwd=phase)
        staged()
        archived = next((phase/'openspec/changes/archive').glob('????-??-??-' + name))/'tasks.md'
        with contextlib.redirect_stdout(io.StringIO()):
            approval.apply(name, 'archive', archived.relative_to(root).as_posix(), '自动检查：证据已提交', 'Local', 'fixture-8', head, True)
        staged()
        commit('验收归档')                # C3
        self.assertEqual(run('git', 'rev-list', '--count', base + '..HEAD'), '3')
        check_mr.check(base)
        rows = [json.loads(s) for s in (ops/'records/jf-demo.jsonl').read_text().splitlines()]
        self.assertEqual(len(rows), 18)
        edit(src, '已归档')
        write(src, 'sample = False')
        staged()
        commit('after', blocked='已归档')


if __name__ == '__main__':
    unittest.main()
