# Tasks

- [x] 1.1 Write failing tests for both ways to sign off and for the code rules, then replace the section text; verify `tests/test_claude_md_install.py` passes
- [x] 1.2 Update the README row for `confirm-gate`; verify by reading it against the spec
- [x] 1.3 Bump to 6.11.0 with CHANGELOG and `uv lock`; verify `uv lock --check`
- [x] 1.4 Run the full test suite, `scripts/check_pii.py --require-terms` and `openspec validate --strict`; all exit 0
