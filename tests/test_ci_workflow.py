"""The CI matrix: pull requests test macOS on the newest Python only; main tests everything."""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

_CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"

_EXCLUDE = re.compile(
    r"\$\{\{ fromJSON\(github\.event_name == 'pull_request' && '(?P<on_pr>\[.*\])' \|\| '\[\]'\) \}\}"
)


def _matrix() -> dict:
    return yaml.safe_load(_CI.read_text(encoding="utf-8"))["jobs"]["test"]["strategy"]["matrix"]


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
