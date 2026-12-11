## 1. Test

- [x] 1.1 Red: add `tests/test_typecheck.py` and verify it fails against the original `context_window_warning.py` type error
- [x] 1.2 Green: verify it passes on the current tree and that the seeded-error test reports the error

## 2. Release

- [x] 2.1 CHANGELOG 4.17.2, `pyproject.toml` bump, `uv lock`; full suite and `openspec validate` pass
