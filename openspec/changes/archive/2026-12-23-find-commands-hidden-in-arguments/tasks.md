## 1. Tests first

- [x] 1.1 `tests/test_bash_hard_deny_hidden_commands.py`, seen failing on the previous release: refused and harmless
  lines for each shape, lines whose old refusal must stay, padded lines through the whole hook process

## 2. Implementation

- [x] 2.1 Wrappers and `fd -x` behind a guard (D1, D2, D6)
- [x] 2.2 Option values and shell escapes (D3, D4, D5)
- [x] 2.3 Tools that delete, moves through a variable (D7), crontab (D8), piped functions, telemetry reads
- [x] 2.4 Move self-contained helpers out of `bash_hard_deny.py`, which had passed the hook's own limit for a script

## 3. Verification

- [x] 3.1 Pinned outcomes file unchanged and its replay passes
- [x] 3.2 Local history replay in each command's own directory: 103,576 commands, 6 newly refused, 0 newly allowed;
  without files: 94,340 commands, 6 and 0
- [x] 3.3 Every pinned command joined with 23 new constructs in four ways: 36,248 lines, 0 newly allowed
- [x] 3.4 Full suite, type check and personal-details check

## 4. Release 5.7.0

- [x] 4.1 README limits text, CHANGELOG, version, `uv lock`
