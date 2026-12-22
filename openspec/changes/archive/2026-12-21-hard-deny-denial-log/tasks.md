# Tasks

Hook tests call `check_command`/`check_command_detailed` or feed `main()` JSON on stdin. No test
or manual check runs a command the hook is expected to block, and test strings live in test files,
never on a Bash command line.

## 1. Pin today's outcomes

- [x] 1.1 With a throwaway pytest plugin outside the repo that wraps `hooks.bash_hard_deny.check_command`, harvest every command string the existing `tests/test_bash_hard_deny*.py` tests use. Record each string's blocked or allowed outcome under the fixed context in design.md D6, then write `tests/data/bash_hard_deny_outcomes.json`, dropping strings with temp paths or personal-details findings. Verify: the file exists, `python3 scripts/check_pii.py --require-terms` is clean, and the entry count is recorded in the agent WORKLOG.
- [x] 1.2 Add `tests/test_bash_hard_deny_outcomes.py`, which replays the file and asserts each outcome. Its module docstring states the limits from D6. Verify: it passes on the unchanged code.

## 2. Telemetry store, query, recover, test isolation

- [x] 2.1 In `tests/conftest.py`'s autouse fixture, set `CCST_HOOKS_DIR` to a fresh temp directory. Add one test that points `telemetry_store._DEFAULT_HOOKS_DIR` at a sentinel path and asserts a refusal through `main()` never creates it. Verify: `uv run --extra dev pytest -q tests/test_telemetry*.py tests/test_ccst_telemetry*.py` passes.
- [x] 2.2 Red: tests in `tests/test_telemetry_store.py`. An old-DDL store gains `detail` on `connect` and keeps its rows with `detail == ""`. Calling `connect` twice on it works. A simulated concurrent add between the check and the `ALTER` (monkeypatched) still connects. Tests in `tests/test_telemetry.py` that `log_event` writes `TelemetryEntry.detail`. Verify: the new tests fail.
- [x] 2.3 Green: implement D4 in `telemetry_store.py` and add `detail: str = ""` to `TelemetryEntry`/`log_event`. Verify: 2.2 passes.
- [x] 2.4 Red then green: `ccst telemetry query --detail` appends ` detail=<text>`, and output without it is unchanged (`tests/test_ccst_telemetry_query.py`). Verify: tests pass and `CCST_NO_AUTO_SYNC=1 uv run python -m cc_session_tools.cli.ccst telemetry query --help` lists `--detail`.
- [x] 2.5 Red then green: `command_recovery` finds a command behind a `bash-hard-deny` hash (`tests/test_command_recovery.py`), and its module docstring names both hooks. Verify: tests pass.

## 3. Rule and trigger on every refusal

- [x] 3.1 Red: new `tests/test_bash_hard_deny_reasons.py` with every scenario in the denial-reasons spec and the trigger scenario in the command-positions delta. Also one refusal per verdict name, checking `check_command_detailed(...).rule`, and a check that no trigger identifier contains text from the command. Verify: the tests fail.
- [x] 3.2 Green: implement D1 and D2. Convert every `opaque = True` and `unresolvable_delete = True` site to a list entry, add `Denial`, `check_command_detailed`, the rule line helper and the mention mapping, and keep `check_command` returning the message. Extend `tests/test_bash_hard_deny_outcomes.py` to assert every refusal's rule is in the spec list and that `delete-opaque` always has an opacity trigger. Verify: 3.1 and 1.2 pass, and every existing `tests/test_bash_hard_deny*.py` test passes (any test comparing a whole message is updated only by the appended rule line).

## 4. Log each refusal

- [x] 4.1 Red: JSON-on-stdin tests of `main()` with `CCST_HOOKS_DIR` at `tmp_path`:
  - a refusal writes exactly one row with the spec's hook, decision, verdict, `sha256:` hash of the command and `trigger=` detail;
  - an allowed command writes none;
  - an analysis error writes verdict `analysis-error` with `trigger=exception:<type>`;
  - an unwritable `CCST_HOOKS_DIR` still gives exit 2 and the refusal on stderr.

  Verify: the tests fail.
- [x] 4.2 Green: implement D3 in `main()`. Verify: 4.1 passes along with all `tests/test_bash_hard_deny*.py`.

## 5. Documentation

- [x] 5.1 Update the module docstring of `bash_hard_deny.py` (rule line, telemetry), the `bash-hard-deny` description in `lib/hook_registry.py` (adds "logs each refusal to telemetry"), README's `bash-hard-deny` paragraph and its telemetry paragraph (refusals logged with rule and trigger identifiers, no command text, `ccst telemetry query --hook bash-hard-deny --decision deny --detail`, `ccst telemetry recover`), and CHANGELOG `## [Unreleased]`. Verify: `uv run --extra dev pytest -q tests/test_ccst_hooks*.py tests/test_shipped_skill_references.py` passes.

## 6. Full verification

- [x] 6.1 `CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest -q < /dev/null` and `uv run --extra dev mypy src` both exit 0. Verify: both exit codes are 0, with results recorded in the agent WORKLOG.

## Workflow follow-up

- Sync specs and archive: `openspec archive hard-deny-denial-log`.
- `python3 scripts/check_pii.py --require-terms`.
- Commit with conventional, imperative messages and no attribution lines. Do not push, open a PR, merge or tag.
