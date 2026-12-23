## 1. Tests first

- [x] 1.1 `tests/test_bash_hard_deny_wrong_refusals.py`: every allowed shape fails and every hostile
  neighbour is already refused before the change

## 2. Implementation

- [x] 2.1 Runner code texts and the writer exemption (D1), linear in the length of the line
- [x] 2.2 `[` (D2), path words (D3), git inspection (D4), `--help` (D5), heredoc message (D6)
- [x] 2.3 The scratchpad tests use `tmp_path` again: a `popen-gwN` folder name is no longer refused

## 3. Verification

- [x] 3.1 Pinned outcomes file unchanged and its replay passes
- [x] 3.2 Local history replay: 94,064 commands, 0 newly refused, 31 newly allowed (10 runner, 14 `[`,
  6 git inspection, 1 remote-delete mention beside `[`), each read
- [x] 3.3 Full suite, type check and personal-details check

## 4. Release 5.4.5

- [x] 4.1 README limits text, CHANGELOG, version, `uv lock`
