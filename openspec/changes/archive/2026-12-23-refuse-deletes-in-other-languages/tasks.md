## 1. Tests first

- [x] 1.1 `tests/test_bash_hard_deny_inline_deletes.py`: each new refusal fails before the change; each
  allowance and each hostile neighbour of D5 already has its final outcome, except the D5 cases themselves

## 2. Implementation

- [x] 2.1 `hard_deny_languages.py`: Python names and deletes (D2, D3), Node (D4), other languages (D6)
- [x] 2.2 Wire them into inline code, heredocs, piped code and script files beside the old checks (D1)
- [x] 2.3 Python that only names a delete (D5)
- [x] 2.4 Analysis time stays linear for long scripts and long inline code

## 3. Verification

- [x] 3.1 Pinned outcomes file unchanged and its replay passes
- [x] 3.2 Local history replay: 94,340 commands, 0 newly refused, 0 newly allowed; and 29,168 Python and Node
  commands with their real working directory, so that script files are read: 0 and 0
- [x] 3.3 Full suite, type check and personal-details check

## 4. Release 5.5.0

- [x] 4.1 README limits text, CHANGELOG, version, `uv lock`
