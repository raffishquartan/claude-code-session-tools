## 1. Setting

- [x] 1.1 Failing tests for `parse_branch_pushes_free` (unset, `code`, `free`, other) and the doctor line
- [x] 1.2 Implement both

## 2. Gate

- [x] 2.1 Failing tests: freed commands, commands still gated, default unchanged, scripts and nested commands
- [x] 2.2 Thread the setting through `shell_actions` and `confirm_8digit`

## 3. Push hook

- [x] 3.1 Failing tests with a real repository: fast-forward, new branch, tag, deletion, non-fast-forward, unknown remote object
- [x] 3.2 Implement in `pre_push`

## 4. Release

- [x] 4.1 README, CHANGELOG, version 6.5.0, `uv lock`
- [x] 4.2 Full test suite, `openspec validate --specs`, personal-details check
