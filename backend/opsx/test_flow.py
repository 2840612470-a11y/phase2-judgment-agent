"""Real Git hooks and OpenSpec in a disposable repository; no real decisions."""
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


class Flow(unittest.TestCase):
    def test_flow(self):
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
                self.assertNotEqual(p.returncode,0)
                self.assertIn(blocked,p.stderr)
            else:
                self.assertEqual(p.returncode,0,p.stdout+p.stderr)
            return p.stdout.strip()

        def commit(blocked=None):
            run('git','add','-A')
            run('git','commit','-qm','fixture',blocked=blocked)

        def write(path, content='fixture'):
            if not path.parent.is_dir():
                path.parent.mkdir(parents=True)
            path.write_text(content+'\n')

        def edit(path, blocked=None):
            event = dict(cwd=str(root),tool_name='Edit',tool_input={'file_path':str(path)})
            run(sys.executable,'-B',ops/'pre_write.py',data=json.dumps(event),blocked=blocked)

        name = 'jf-demo'
        run('git','init','-q','-b','feature-jianfa-judgment')
        run('git','config','core.autocrlf','false')
        run('git','config','user.email','fixture@example.invalid')
        run('git','config','user.name','Fixture')
        old = root/'backend/app/gateway/demo.py'
        write(old)
        commit()
        base = approval.git('rev-parse','HEAD')
        for _ in range(2):
            run(sys.executable,'-B',ops/'commit_gate.py','install')
        run('git','switch','-qc','feat/'+name)
        src = root/'backend/app/multi_agent/demo.py'
        edit(old,'尚无验证记录')
        write(old,'changed = True')
        commit('尚无验证记录')
        write(old)
        edit(src,'尚无验证记录')
        write(src,'sample = True')
        commit('尚无验证记录')
        src.unlink()
        run(shutil.which('openspec'),'new','change',name,cwd=phase)
        folder = phase/'openspec/changes'/name
        plan = phase/'docs/superpowers/plans/2026-12-17-jf-demo.md'
        spec = '## ADDED Requirements\n\n### Requirement: Isolation\nThe system SHALL isolate files.\n\n#### Scenario: New file\n- **WHEN** a file is created\n- **THEN** it stays isolated.'
        documents = [(folder/'explore.md','Scope and examples'),(folder/'proposal.md','## Why\nIsolation\n\n## What Changes\n- Separate files'),(folder/'specs/demo/spec.md',spec),(folder/'design.md','Design'),(folder/'tasks.md','- [ ] 1. Demonstrate isolation'),(plan,'Plan'),(src,'sample = True'),(folder/'verify.md','Verified')]
        for i, stage in enumerate(gate.STEPS):
            if stage=='archive':
                run(shutil.which('openspec'),'archive',name,'--yes',cwd=phase)
                ev = next((phase/'openspec/changes/archive').glob('????-??-??-'+name))/'tasks.md'
            else:
                ev, text = documents[i]
                if stage=='executing-plans':
                    edit(src)
                    edit(old)
                    write(old,'changed = True')
                    write(folder/'tasks.md','- [x] 1. Demonstrate isolation')
                write(ev,text)
            commit()
            head = approval.git('rev-parse','HEAD')
            if stage in gate.MANUAL_STAGES:
                approval.apply(name,stage,ev.relative_to(root).as_posix(),'验证通过，评审通过，已核对隔离样例','Local',f'fixture-{i}',head)
            else:
                approval.apply(name,stage,ev.relative_to(root).as_posix(),'自动检查：证据已提交','Local',f'fixture-{i}',head,True)
            commit()
        check_mr.check(base)
        rows = [json.loads(s) for s in (ops/'records/jf-demo.jsonl').read_text().splitlines()]
        self.assertEqual(len(rows),18)
        for i in range(18):
            try:
                self.assertNotEqual(gate.replay(rows[:i]+rows[i+1:]),(None,False))
            except ValueError:
                pass
        edit(src,'已归档')
        write(src,'sample = False')
        commit('已归档')
