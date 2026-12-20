import ast
import os
import subprocess
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "app" / "judgment_agent"


def test_core_has_no_imports_from_demo_package():
    for path in CORE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("demo"), path
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("demo"):
                raise AssertionError(path)


def test_core_imports_without_repo_root_on_path():
    env = dict(os.environ)
    env.update({
        "PYTHONPATH": str(CORE.parent),
        "JUDGMENT_DATABASE_DSN": "",
        "JUDGMENT_ENV_FILE": str(CORE / "nonexistent.env"),
    })
    result = subprocess.run(
        [sys.executable, "-c", "import judgment_agent.runtime.engine, judgment_agent.main"],
        cwd=str(CORE.parent), capture_output=True, text=True, env=env, check=False,
    )
    assert result.returncode == 0, result.stderr[-500:]
