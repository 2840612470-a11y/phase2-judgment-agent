"""Bash 钩子仅在执行门禁入口、位于门禁目录或改写 Git 命令时要求确认。"""
import unittest

import gate
import pre_write


class BashReviewTest(unittest.TestCase):
    def test_sensitive_commands(self):
        for cmd in (
            'python3 -B backend/opsx/approval.py jf-demo design e.md ClaudeCode req-1 abc',
            'python3 -B backend/opsx/auto_check.py jf-demo explore e.md ClaudeCode req-1',
            'python3 -B backend/opsx/gate.py jf-demo status',
            'python3 -B backend/opsx/commit_gate.py auto',
            'python3 -B backend/opsx/pre_write.py',
            '/usr/bin/python3 -B backend/opsx/check_mr.py abc',
            'cd backend/opsx && python3 -B auto_check.py jf-demo explore e.md ClaudeCode req-1',
            './backend/opsx/gate.py jf-demo check',
            'python3 -m backend.opsx.gate jf-demo status',
            'FOO=1 python3 -B backend/opsx/gate.py jf-demo status',
            'git commit -m "x"',
            'git -C . push origin main',
            'git checkout -b feat/jf-new',
            'git switch main',
            'git reset --hard HEAD~1',
            'git rebase -i HEAD~2',
            'git merge feature-jianfa-judgment',
            'git cherry-pick abc123',
            'git restore --staged x',
            'git stash',
            'git clean -fd',
        ):
            self.assertTrue(pre_write.bash_needs_review(cmd, gate.ROOT), cmd)

    def test_ordinary_commands(self):
        for cmd in (
            'sed -n \'1,80p\' backend/opsx/pre_write.py',
            'cat backend/opsx/test_pre_write.py',
            'grep -rn opsx backend/opsx/pre_write.py',
            'ls backend/opsx',
            'python3 -B backend/opsx/test_pre_write.py',
            'python3 -m pytest backend/opsx/test_pre_write.py',
            'python3 -c "print(\'backend/opsx/gate.py\')"',
            'git status --short',
            'git log --oneline -5',
            'git diff -- backend/opsx/pre_write.py',
            'git show HEAD:backend/opsx/pre_write.py',
            'git rev-parse HEAD',
            'git branch --show-current',
            'python3 -m pytest tests',
            'ls backend',
            'pytest -q backend/tests/test_api_routes.py',
        ):
            self.assertFalse(pre_write.bash_needs_review(cmd, gate.ROOT), cmd)

    def test_gate_directory_cwd(self):
        self.assertTrue(pre_write.bash_needs_review('ls', gate.HERE))
        self.assertTrue(pre_write.bash_needs_review('python3 -B pre_write.py', gate.HERE))


if __name__ == '__main__':
    unittest.main()
