## 1. Check

- [x] 1.1 Write failing tests for each scenario in `tests/test_pii_guard.py`
- [x] 1.2 Implement `scripts/check_pii.py` until they pass
- [x] 1.3 Add a test that runs the check over the repository and watch it fail on the current tree

## 2. Scrub

- [x] 2.1 Replace personal details in source, skills and tests; full test suite passes
- [x] 2.2 Replace them in README, CHANGELOG, docs and openspec
- [x] 2.3 The repository check and a run with the private list both pass

## 3. Verify and release

- [x] 3.1 Independent sweep by a fresh agent; fix what it finds
- [x] 3.2 Bump the patch version, `uv lock`, CHANGELOG entry
