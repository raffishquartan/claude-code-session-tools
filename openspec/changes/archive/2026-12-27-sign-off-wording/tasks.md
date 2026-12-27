# Tasks

- [x] 1.1 Write failing tests for both ways to sign off and for the code rules, then replace the section text; verify `tests/test_claude_md_install.py` passes
- [x] 1.2 Update the README row for `confirm-gate`; verify by reading it against the spec
- [x] 1.3 Write failing tests for calls that no code unlocks and for the `confirm-8digit:gated-tools` doctor line, then add both; verify `tests/test_ccst_doctor.py` passes
- [x] 1.4 Bump to 6.11.0 with CHANGELOG and `uv lock`; verify `uv lock --check`
- [x] 1.5 Run the full test suite, `scripts/check_pii.py --require-terms` and `openspec validate --specs`; all exit 0
