"""Run the CI type check (`mypy src`) as part of the test suite.

CI runs `uv run mypy src` as its own step, so a plain `uv run pytest` used to pass locally on
code CI then rejected. Running the same command here keeps the two in step."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _mypy(*targets: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mypy", *targets],
        capture_output=True, text=True, cwd=str(cwd),
    )


def test_mypy_flags_a_type_error(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def f(x: int) -> str:\n    return x\n")
    result = _mypy(str(bad), cwd=tmp_path)
    assert result.returncode == 1
    assert "bad.py:2" in result.stdout


def test_source_tree_passes_the_ci_type_check():
    result = _mypy("src", cwd=REPO_ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
