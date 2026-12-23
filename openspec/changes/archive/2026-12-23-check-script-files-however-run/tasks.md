## 1. Tests first

- [x] 1.1 `tests/test_bash_hard_deny_script_files.py`: 63 cases fail on the previous release; symlinks, NUL bytes, several
  files in a line, and many large files through the whole hook process

## 2. Implementation

- [x] 2.1 Read every recorded execution (D1, D2, D3)
- [x] 2.2 Parse shell scripts (D4) with a size limit (D5)

## 3. Verification

- [x] 3.1 Pinned outcomes file unchanged and its replay passes
- [x] 3.2 Local history replay in each command's own directory: 103,576 commands, 24 newly refused, 0 newly allowed; without
  files: 94,340 commands, 0 and 0
- [x] 3.3 Full suite, type check and personal-details check

## 4. Release 5.6.0

- [x] 4.1 README limits text, CHANGELOG, version, `uv lock`
