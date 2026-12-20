## 1. Hook modes

- [x] 1.1 Failing tests for pre-commit, commit-msg and pre-push in `tests/test_pii_hooks.py`
- [x] 1.2 Implement `--hook` modes in `scripts/check_pii.py` until they pass

## 2. Installer

- [x] 2.1 Failing tests for install, chaining, missing checker, refusal, uninstall, status and the
      mandatory-list setting
- [x] 2.2 Implement `scripts/pii_hooks.py` until they pass

## 3. Rules and documentation

- [x] 3.1 Rewrite the personal-information section of `.claude/CLAUDE.md`
- [x] 3.2 `docs/personal-details-guard.md`, README link, CHANGELOG entry under 5.0.0

## 4. Verify

- [x] 4.1 Full test suite, `mypy src`, `check_pii.py --require-terms`
- [x] 4.2 Archive the change
