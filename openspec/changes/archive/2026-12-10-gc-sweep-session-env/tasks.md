## 1. Sweep

- [x] 1.1 Red: add `tests/test_ccst_gc_sweep_session_env.py` covering dry run, execute, symlinks and files, missing directory, the file-appears race, negative age and the CLI; verify it fails (import error)
- [x] 1.2 Green: add `sweep_session_env` and `format_sweep_report` to `session_gc.py` and the `gc sweep-session-env` verb to `ccst.py`; verify the tests pass

## 2. Docs and release

- [x] 2.1 Document in the README; bump to 4.15.0, `uv lock`, CHANGELOG; verify `uv run pytest -q` and `openspec validate gc-sweep-session-env` pass
