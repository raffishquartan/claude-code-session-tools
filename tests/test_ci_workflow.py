"""The CI matrix: the suite is split between jobs; pull requests test fewer Pythons; main tests everything."""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import yaml

_CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
_PYPROJECT = _CI.parents[2] / "pyproject.toml"

_EXCLUDE = re.compile(
    r"\$\{\{ fromJSON\(github\.event_name == 'pull_request' && '(?P<on_pr>\[.*\])' \|\| '\[\]'\) \}\}"
)


def _workflow() -> dict:
    return yaml.safe_load(_CI.read_text(encoding="utf-8"))


def _matrix() -> dict:
    return _workflow()["jobs"]["test"]["strategy"]["matrix"]


def _numeric(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def test_pull_requests_test_the_newest_python_and_on_linux_the_oldest_too() -> None:
    matrix = _matrix()
    match = _EXCLUDE.fullmatch(matrix["exclude"])
    assert match, "exclude must apply to pull_request events only, and be empty otherwise"
    oldest, *middle, _newest = sorted(matrix["python-version"], key=_numeric)
    assert matrix["os"] == ["ubuntu-latest", "macos-latest"]
    # Below 3.14 some file checks raise where 3.14 answers, so Linux keeps the oldest.
    assert json.loads(match["on_pr"]) == [
        *({"os": "ubuntu-latest", "python-version": version} for version in middle),
        *({"os": "macos-latest", "python-version": version} for version in (oldest, *middle)),
    ]


def test_the_shards_of_a_job_are_the_whole_suite() -> None:
    shards = _matrix()["shard"]
    assert shards == list(range(1, len(shards) + 1))
    runs = [step.get("run", "") for step in _workflow()["jobs"]["test"]["steps"]]
    assert f"uv run pytest -q -n auto --shard ${{{{ matrix.shard }}}}/{len(shards)}" in runs


def test_the_matrix_tests_every_python_the_package_declares() -> None:
    pyproject = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    declared = [
        match[1]
        for classifier in pyproject["project"]["classifiers"]
        if (match := re.fullmatch(r"Programming Language :: Python :: (3\.\d+)", classifier))
    ]
    assert _matrix()["python-version"] == declared
    assert "3.14" in declared


def test_tests_run_in_parallel() -> None:
    runs = [step.get("run", "") for step in _workflow()["jobs"]["test"]["steps"]]
    assert any(run.startswith("uv run pytest -q -n auto") for run in runs)
    dev = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]["dev"]
    assert any(dependency.startswith("pytest-xdist") for dependency in dev)


def test_only_runs_that_run_jobs_for_one_pull_request_share_a_concurrency_group() -> None:
    # Everything else (main, manual runs, title or body edits) gets its own run id as its group.
    assert _workflow()["concurrency"] == {
        "group": "ci-${{ github.event_name == 'pull_request' && (github.event.action != 'edited' "
        "|| github.event.changes.base != null) && github.event.pull_request.number || github.run_id }}",
        "cancel-in-progress": True,
    }


def test_every_job_has_a_time_limit() -> None:
    limits = {name: job.get("timeout-minutes") for name, job in _workflow()["jobs"].items()}
    assert limits == {"test": 30, "install-check": 5}
