## 1. Tests first

- [x] 1.1 `tests/test_bash_hard_deny_remote_calls.py`, seen failing on the previous release: refused and allowed lines
  for each tool, padded lines through the whole hook process

## 2. Implementation

- [x] 2.1 Move the git word checks to `hard_deny_git.py`, in a commit of its own (`bash_hard_deny.py` was at the size
  above which the hook refuses to read a script)
- [x] 2.2 `gh`, `curl`, `wget`, `http` and `xh` from parsed words (D1 to D5)
- [x] 2.3 `update-ref`, `send-pack`, `xargs git branch` and git commands in Python (D6 to D8)

## 3. Verification

- [x] 3.1 Pinned outcomes file unchanged and its replay passes
- [x] 3.2 Local history replay in each command's own directory: 103,576 commands, 3 newly refused, 0 newly allowed
- [x] 3.3 Every pinned command joined with 20 new constructs in four ways: 31,520 lines, 0 newly allowed
- [x] 3.4 Full suite, type check and personal-details check

## 4. Release 5.8.0

- [x] 4.1 README limits text, CHANGELOG, version, `uv lock`
