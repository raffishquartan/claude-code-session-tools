## Why

`bash-hard-deny` refusals cannot be reviewed afterwards. The hook writes no telemetry, so
`ccst telemetry query --decision deny` finds nothing. A refusal message also does not say which
rule fired. A review of one week's sessions found the hook's opaque-command refusal in at least
four sessions where "delete" was only text. On 2026-12-21 it refused a shell `for` loop that ran a
`ccst pdata add` command held in a variable three times, then a `ccst pdata list` with a row
limit. Before the false refusals can be fixed safely, they need to be visible and countable by
cause.

Observed by reading `src/hooks/bash_hard_deny.py` and calling `check_command` on test strings:

- `main()` prints the refusal and exits 2. It writes no telemetry row. Running
  `ccst telemetry query --hook bash-hard-deny --since 30d` returns "No matching telemetry events".
- The opaque-command refusal has one fixed text ("the command runs code this hook cannot read (a
  variable or substitution as a command or script, eval, source, ...) and mentions a delete"). It
  does not say which kind of construct made the command opaque. The other refusals do not carry a
  stable rule name that could be counted.

This change makes refusals visible. It does not change what is blocked or allowed. The fix for the
false refusals (resolving a variable command word, narrowing the opaque search, treating some
`awk` programs as ordinary) was designed and then withdrawn after an adversarial review found ways
it would let real deletions through. design.md records it as deferred; it needs its own design
with the user.

## What Changes

- Every refusal message ends with a line naming the rule that fired and, for delete refusals, the
  kind of trigger, as fixed identifiers (for example
  `bash-hard-deny rule: delete-opaque (trigger: opaque-runner:awk)`).
- Every refusal writes one telemetry row: hook `bash-hard-deny`, decision `deny`, the rule as the
  verdict, the SHA-256 of the command as `input_hash` (the format `bash-security-review` already
  uses), and the trigger identifiers in a new `detail` field. The detail holds only identifiers
  from the hook's own fixed lists. It holds no command text, paths or variable names.
- The telemetry store gains the `detail` field. Older stores get it the first time they are
  opened, and two hooks opening an old store at once both succeed.
- `ccst telemetry query` gains `--detail` to print the field. `ccst telemetry recover <hash>` also
  finds commands behind `bash-hard-deny` hashes.
- A new test pins the blocked or allowed outcome of every command the existing hook tests use, so
  this change and later ones cannot alter an outcome unnoticed.

Version effect: minor (a new telemetry column and query flag; no change in what is blocked).

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-denial-reasons`: the rule and trigger line in every refusal message.
- `hooks/bash-hard-deny-denial-log`: the telemetry row for each refusal, the `detail` field, and
  reading refusals back with `ccst telemetry query` and `ccst telemetry recover`.

### Modified Capabilities

- `hooks/bash-hard-deny-command-positions`: the opaque-command refusal names which kind of
  construct made the command opaque. What is blocked does not change.

## Impact

`src/hooks/bash_hard_deny.py`, `src/cc_session_tools/lib/telemetry_store.py`,
`src/hooks/telemetry.py`, `src/hooks/telemetry_query.py`,
`src/cc_session_tools/lib/command_recovery.py`, `src/cc_session_tools/lib/hook_registry.py`
(description), `tests/conftest.py` (telemetry directory isolation), new and updated tests, README,
CHANGELOG.
