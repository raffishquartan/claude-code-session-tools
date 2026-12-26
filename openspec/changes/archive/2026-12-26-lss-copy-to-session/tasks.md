# Tasks

## 1. Copy

- [x] 1.1 Clear `CLD_SESSION_DIR` for every test in `tests/conftest.py`; verify no file appears in the running session's `working/`
- [x] 1.2 Write failing tests for every scenario in the spec's copy, overwrite and failure requirements, then implement the copy; verify `tests/test_last_screenshot.py` passes
- [x] 1.3 Exit 0 with a warning and a note when the screenshot folder cannot be read; verify by a test that makes reading fail
- [x] 1.4 Name the copy, or its failure, in the injected note; verify by the note tests
- [x] 1.5 Update the README hook entry (copy, privacy, ignore line) and environment variable table, the module docstring and the registry description; verify by reading them against the spec

## 2. Release and integration

- [x] 2.1 Bump to 6.6.0 with CHANGELOG and `uv lock`; verify `uv lock --check`
- [x] 2.2 Run the full test suite, mypy (in the suite), `scripts/check_pii.py --require-terms` and `openspec validate --strict`; all exit 0
