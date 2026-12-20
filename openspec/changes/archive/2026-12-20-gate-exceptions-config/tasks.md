## 1. Configuration-driven exceptions

- [x] 1.1 Failing tests: parser accepts valid rules and rejects each invalid shape
- [x] 1.2 Failing tests: hook exempts only through configured rules; invalid config exempts nothing
- [x] 1.3 Add `src/cc_session_tools/lib/confirm_gate_exceptions.py`; remove built-in exceptions
  from `src/hooks/confirm_8digit.py` and match configured rules
- [x] 1.4 `ccst doctor` check, with tests

## 2. Tests use neutral names

- [x] 2.1 Replace names of real services and products in test files and fixtures with invented
  ones, without weakening any assertion

## 3. Docs and release

- [x] 3.1 README: setup, check, error-to-fix table
- [x] 3.2 CHANGELOG 5.0.0, version, `uv lock`; full `uv run pytest -q`, `uv run mypy src` and
  `scripts/check_pii.py --require-terms` pass
