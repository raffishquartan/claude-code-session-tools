## Context

Evidence: the CI log for the failing run showed only the `Type check` step failing (`context_window_warning.py:285`), the same error reproduces locally with `uv run mypy src`, and `main`'s run for PR 198 was already red. The local gap was that nothing in `uv run pytest` ran mypy.

## Decisions

- **A pytest test, not a plugin or a git hook.** It needs no new dependency (mypy is already in the `dev` extra), works wherever `uv run pytest` works (worktrees, agents, CI), and cannot be skipped by `--no-verify`. A git hook was ruled out for this stack.
- **Same command as CI** (`mypy src`, repo root, configuration from `pyproject.toml`) so the two cannot diverge.
- **A seeded-error test** guards against the check passing vacuously (wrong cwd, mypy not importable returns non-zero, so the clean-tree test would fail loudly rather than pass).
- Cost: roughly 10 seconds uncached; the mypy cache makes reruns faster.
- CI keeps its separate mypy step: clearer failure attribution and it fails before the longer test run.

## Adversarial review

- If mypy is missing from the environment the clean-tree test fails (non-zero exit from `python -m mypy`), which is the desired loud failure.
- Tests directories are not type-checked (matches CI, which checks `src` only); widening that is a separate decision.
