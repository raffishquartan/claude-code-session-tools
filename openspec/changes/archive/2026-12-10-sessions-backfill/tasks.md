## 1. Library

- [x] 1.1 Red: `tests/test_sessions_backfill.py` (dry run, insert, existing rows, rerun, no transcript, forks, non-session dirs, date bounds, report text); fails on import
- [x] 1.2 Green: `lib/sessions_backfill.py`

## 2. CLI

- [x] 2.1 Red: `tests/test_ccst_sessions_backfill_cli.py`; fails before the command exists
- [x] 2.2 Green: `ccst sessions backfill` with `--execute`, `--since`, `--before`, `--sessions-db`

## 3. Docs and release

- [x] 3.1 README, CHANGELOG 4.17.0, `pyproject.toml` bump, `uv lock`; full suite and `openspec validate` pass
