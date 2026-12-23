"""The CI matrix: pull requests test macOS on the newest Python only; main tests everything."""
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


def test_pull_requests_exclude_every_macos_python_but_the_newest() -> None:
    matrix = _matrix()
    match = _EXCLUDE.fullmatch(matrix["exclude"])
    assert match, "exclude must apply to pull_request events only, and be empty otherwise"
    older = sorted(matrix["python-version"], key=_numeric)[:-1]
    assert "macos-latest" in matrix["os"]
    assert json.loads(match["on_pr"]) == [
        {"os": "macos-latest", "python-version": version} for version in older
    ]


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
    assert "uv run pytest -q -n auto" in runs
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
    assert limits == {"test": 15, "install-check": 5}
