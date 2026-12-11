## Why

CI runs `uv run mypy src` and `uv run pytest -q` as separate steps. Locally only pytest was run, so code with a type error passed locally and failed in CI: `main` was red from 4.12.1 until the type error was fixed, and a second error slipped into an unmerged PR the same way.

## What Changes

- New `tests/test_typecheck.py` runs `python -m mypy src` from the repo root and fails with mypy's output if it exits non-zero, so `uv run pytest` includes the CI type check. A second test confirms the helper reports a type error in a seeded file, so the check cannot silently stop checking.
- The CI mypy step stays (it fails fast with a clear job step before the tests start).
- Patch bump 4.17.1 to 4.17.2 (developer tooling only); CHANGELOG entry.
- Out of scope: a git hook (pre-commit/pre-push) installed by `ccst install-everything`, which the user ruled out for this stack.

## Capabilities

### New Capabilities
- `dev/type-check-in-tests`: the CI type check runs inside the local test run.

### Modified Capabilities

## Impact

- New `tests/test_typecheck.py`; `CHANGELOG.md`; `pyproject.toml`; `uv.lock`. The test run gains the mypy runtime (about 10 seconds, less with the mypy cache).
