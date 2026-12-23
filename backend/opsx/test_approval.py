import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import approval
import gate


class DecisionTest(unittest.TestCase):
    both = '验证通过，评审通过，已核对范围和长度边界'

    def git(self,*args):
        subprocess.run(['git',*args],cwd=self.root,check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for key, val in [('ROOT', self.root), ('HERE', self.root/'module/opsx')]:
            p = patch.object(gate,key,val)
            p.start()
            self.addCleanup(p.stop)
        gate.HERE.mkdir(parents=True)
        self.file = gate.HERE/'records/jf-demo.jsonl'
        self.git('init','-q','-b','feat/jf-demo')
        self.git('config','core.autocrlf','false')
        self.git('config','user.email','fixture@example.invalid')
        self.git('config','user.name','Fixture')
        self.ev = 'openspec/changes/jf-demo/explore.md'
        self.prepare(self.ev)
        p = patch.object(approval,'confirm',return_value=True)
        self.dialog = p.start()
        self.addCleanup(p.stop)

    def prepare(self,ev):
        target = self.root/ev
        if not target.parent.is_dir():
            target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text('simulation only: '+ev+'\n')
        self.git('add','.')
        self.git('commit','-qm','fixture')

    def decide(self,msg,idx=0,step='explore',ev=None,reviewed=None):
        reviewed = reviewed or approval.git('rev-parse','HEAD')
        with contextlib.redirect_stdout(io.StringIO()):
            approval.apply('jf-demo',step,ev or self.ev,msg,'Local',f'fixture-{idx}',reviewed)

    def test_version_before_dialog(self):
        shown = approval.git('rev-parse','HEAD')
        self.prepare('other.txt')
        with self.assertRaisesRegex(ValueError,'展示版本'):
            self.decide(self.both,reviewed=shown)
        self.dialog.assert_not_called()
        self.assertFalse(self.file.exists())

    def test_write_failure(self):
        self.decide('验证失败，缺少历史样例')
        before = self.file.read_bytes()
        with patch.object(approval.os,'replace',side_effect=OSError('fixture')):
            self.assertRaises(OSError,self.decide,self.both,1)
        self.assertEqual(self.file.read_bytes(),before)
        self.assertEqual(list(self.file.parent.iterdir()),[self.file])
        self.decide(self.both,1)
        self.assertEqual(len(self.rows()),3)

    def test_reserved_opinion(self):
        for reason in ('我还没看材料','我没有核对边界','这是模拟演练','不要记录这次意见','别推进流程'):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                self.decide('验证通过，评审通过，'+reason)
        self.dialog.assert_not_called()

    def rows(self):
        return [json.loads(line) for line in self.file.read_text().splitlines()]

    def test_ambiguous(self):
        for s in ['好的','继续','同意进入下一阶段','验证通过，评审通过','验证通过，评审通过，后续阶段全部同意','验证通过，评审通过，但是暂不批准','验证通过，驳回，已核对全部','验证通过，请你帮我代签','评审通过，本人已核对需求']:
            with self.subTest(s=s), self.assertRaises(ValueError): self.decide(s)
        self.dialog.assert_not_called()
        self.assertFalse(self.file.exists())

    def test_legacy_cli_disabled(self):
        result = subprocess.run([__import__('sys').executable,'-B',Path(__file__).with_name('gate.py'),'jf-demo','explore','approve','fixture','fixture'],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('approval.py',result.stderr)

    def test_cancel_and_stale(self):
        self.dialog.return_value = False
        self.assertRaises(ValueError,self.decide,self.both)
        def change(_):
            (self.root/self.ev).write_text('revised')
            return True
        self.dialog.side_effect = change
        self.assertRaises(ValueError,self.decide,self.both)
        self.assertFalse(self.file.exists())

    def test_dedup_and_reopen(self):
        self.decide(self.both)
        self.decide(self.both)
        self.dialog.assert_called_once()
        self.assertRaises(ValueError,self.decide,'验证通过，评审通过，已核对其他内容')
        self.assertEqual([r['action'] for r in self.rows()],['pass','approve'])
        self.assertEqual(self.rows()[0]['originalMessage'],self.both)
        self.decide('重新打开，备注范围发生变化',1)
        self.assertEqual(gate.replay(self.rows()),('explore',False))

    def test_split_and_reject(self):
        self.decide('验证失败，缺少边界样例')
        self.decide('验证通过，已核对边界',1)
        self.assertEqual(gate.replay(self.rows()),('explore',True))
        self.decide('驳回，缺少历史样例',2)
        self.decide('验证通过，补全历史样例',3)
        self.decide('自评通过，已核对所有样例',4)
        self.assertEqual(gate.replay(self.rows()),('proposal',False))

    def test_changed_evidence(self):
        self.decide('验证通过，已核对边界')
        self.prepare('other.txt')
        self.assertRaises(ValueError,self.decide,'评审通过，已核对边界',1)
        self.assertEqual(len(self.rows()),1)

    def test_wrong_branch_and_evidence(self):
        self.assertRaises(ValueError,self.decide,self.both,0,'proposal')
        self.prepare('other.txt')
        self.assertRaises(ValueError,self.decide,self.both,0,'explore','other.txt')
        self.git('switch','-qc','feature-jianfa-judgment')
        self.assertRaises(ValueError,self.decide,self.both)
        self.dialog.assert_not_called()

    def test_stage_policy(self):
        for stage in gate.STEPS:
            if stage in gate.MANUAL_STAGES:
                approval.require_stage_policy(stage, False)
                self.assertRaisesRegex(ValueError,'本人确认阶段不能自动留痕',approval.require_stage_policy,stage,True)
            else:
                approval.require_stage_policy(stage, True)
                self.assertRaisesRegex(ValueError,'auto_check.py',approval.require_stage_policy,stage,False)

    def test_auto_check_writes_without_dialog(self):
        ev = self.ev
        head = approval.git('rev-parse','HEAD')
        with contextlib.redirect_stdout(io.StringIO()):
            approval.apply('jf-demo','explore',ev,'自动检查：证据已提交','Local','fixture-auto-2',head,True)
        rows = self.rows()
        self.assertEqual([r['action'] for r in rows],['pass','approve'])
        self.assertEqual([r['confirmation'] for r in rows],['auto-check','auto-check'])
        self.assertEqual(gate.replay(rows),('proposal',False))
        self.dialog.assert_not_called()


    def test_staged_evidence(self):
        (self.root/self.ev).write_text('staged evidence\n')
        self.git('add', self.ev)
        head = approval.git('rev-parse','HEAD')
        with contextlib.redirect_stdout(io.StringIO()):
            approval.apply('jf-demo','explore',self.ev,'自动检查：证据已提交','Local','fixture-staged-1',head,True)
        rows = self.rows()
        self.assertEqual([r['action'] for r in rows],['pass','approve'])
        self.assertEqual([r['confirmation'] for r in rows],['auto-check','auto-check'])
        self.assertEqual(rows[0]['commit'], head)

    def test_unstaged_untracked_and_mixed_rejected(self):
        (self.root/self.ev).write_text('unstaged change\n')
        head = approval.git('rev-parse','HEAD')
        with self.assertRaisesRegex(ValueError,'暂存'):
            with contextlib.redirect_stdout(io.StringIO()):
                approval.apply('jf-demo','explore',self.ev,'自动检查：证据已提交','Local','fixture-staged-2',head,True)
        self.git('add', self.ev)
        (self.root/'other.txt').write_text('untracked\n')
        with self.assertRaisesRegex(ValueError,'暂存'):
            with contextlib.redirect_stdout(io.StringIO()):
                approval.apply('jf-demo','explore',self.ev,'自动检查：证据已提交','Local','fixture-staged-3',head,True)
        (self.root/'other.txt').unlink()
        (self.root/self.ev).write_text('modified after add\n')
        with self.assertRaisesRegex(ValueError,'暂存'):
            with contextlib.redirect_stdout(io.StringIO()):
                approval.apply('jf-demo','explore',self.ev,'自动检查：证据已提交','Local','fixture-staged-4',head,True)
        self.assertFalse(self.file.exists())

    def test_all_stages(self):
        d='openspec/changes/jf-demo/'
        paths=[d+x for x in ('explore.md','proposal.md','specs/demo/spec.md','design.md','tasks.md')]+['docs/superpowers/plans/2026-12-16-jf-demo.md',d+'implementation.md',d+'verify.md','openspec/changes/archive/2026-12-16-jf-demo/tasks.md']
        for i,(step,ev) in enumerate(zip(gate.STEPS,paths,strict=True)):
            if i: self.prepare(ev)
            head = approval.git('rev-parse','HEAD')
            with contextlib.redirect_stdout(io.StringIO()):
                if step in gate.MANUAL_STAGES:
                    approval.apply('jf-demo',step,ev,self.both,'Local',f'fixture-{i}',head)
                else:
                    approval.apply('jf-demo',step,ev,'自动检查：证据已提交','Local',f'fixture-{i}',head,True)
        self.assertEqual(len(self.rows()),18)
        self.assertEqual(gate.replay(self.rows()),(None,False))
        self.assertEqual(self.dialog.call_count,2)


if __name__=='__main__':
    unittest.main()
