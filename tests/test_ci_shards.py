"""``--shard I/N`` splits a run between CI jobs; together the parts must hold every test."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SAMPLE = "tests/test_ci_workflow.py"


def _run(*args: str, seed: str = "0") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", _SAMPLE, "--collect-only", "-q", "-o", "addopts=", *args],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False,
        env=os.environ | {"PYTHONHASHSEED": seed},
    )


def _collected(*args: str, seed: str = "0") -> list[str]:
    done = _run(*args, seed=seed)
    # 5: a part of a small file can be empty.
    assert done.returncode in (0, 5), done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if "::" in line]


def test_the_parts_hold_every_test_exactly_once() -> None:
    whole = _collected()
    # A different hash seed for each part, as on separate machines.
    parts = [_collected("--shard", f"{part}/3", seed=str(part)) for part in (1, 2, 3)]
    assert whole
    assert sorted(test for part in parts for test in part) == sorted(whole)


def test_an_id_that_changes_between_jobs_stays_in_its_part(tmp_path: Path) -> None:
    # Some ids hold a date, so two jobs either side of midnight collect different ids.
    (tmp_path / "test_dated.py").write_text(
        "import os\nimport pytest\n\n"
        "@pytest.mark.parametrize('value', [f'{os.environ[\"DAY\"]}-{n}' for n in range(30)])\n"
        "def test_dated(value):\n    pass\n",
        encoding="utf-8",
    )
    numbers: list[str] = []
    for part in (1, 2, 3):
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "test_dated.py", "-p", "conftest", "--collect-only", "-q",
             "--shard", f"{part}/3"],
            cwd=tmp_path, capture_output=True, text=True, timeout=60, check=False,
            env=os.environ | {"DAY": f"day{part}", "PYTHONPATH": str(_ROOT)},
        )
        assert done.returncode == 0, done.stdout + done.stderr
        numbers += [line.rsplit("-", 1)[1] for line in done.stdout.splitlines() if "::" in line]
    assert sorted(numbers) == sorted(f"{n}]" for n in range(30))


@pytest.mark.parametrize("wrong", ["0/3", "4/3", "1", "a/b", "1/0"])
def test_a_wrong_part_stops_the_run(wrong: str) -> None:
    done = _run("--shard", wrong)
    assert done.returncode == 4
    assert "--shard" in done.stderr
