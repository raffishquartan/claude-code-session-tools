"""``--shard I/N``: run part I of N of the collected tests, so that CI can split a run between jobs.

A test's part depends on its function's name and its place among that function's cases, so every job
puts it in the same one.
"""
from __future__ import annotations

import re
import zlib
from collections import Counter

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--shard", metavar="I/N", help="run only part I of N of the tests")


def _part(spec: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)/(\d+)", spec)
    if match is None or not 1 <= int(match[1]) <= int(match[2]):
        raise pytest.UsageError(f"--shard must be I/N with 1 <= I <= N, not {spec!r}")
    return int(match[1]), int(match[2])


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("--shard") is not None:
        _part(config.getoption("--shard"))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    spec = config.getoption("--shard")
    if spec is None:
        return
    part, parts = _part(spec)
    kept: list[pytest.Item] = []
    left: list[pytest.Item] = []
    cases: Counter[str] = Counter()
    for item in items:
        # Not the id of the case: some hold the date, and would move when a job starts after midnight.
        function = item.nodeid.split("[", 1)[0]
        number = zlib.crc32(function.encode()) + cases[function]
        cases[function] += 1
        (kept if number % parts == part - 1 else left).append(item)
    config.hook.pytest_deselected(items=left)
    items[:] = kept
