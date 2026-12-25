## 1. Detection

- [x] 1.1 Failing tests for publish detection (push forms, merges, releases, mentions-only)
- [x] 1.2 Record each program and arguments in the scanner; add `hooks/shell_actions.py` publish
- [x] 1.3 Failing tests, then tables, for cloud-delete and sharing
- [x] 1.4 Failing tests, then detection, for gate-config (shell writes and file tools)

## 2. Gate

- [x] 2.1 Failing tests: blocked without code, approved with code, folder binding, unknown kind,
      crash blocks, no effect when unset
- [x] 2.2 Wire detection into `confirm_8digit`; `onFailure`, doctor check, gate verify keys

## 3. Push hook

- [x] 3.1 Failing tests, then `ccst gate pre-push`

## 4. Ship

- [x] 4.1 README, CHANGELOG (6.1.0), version and lock, spec sync, archive
