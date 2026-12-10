## 1. Shared /tmp

- [x] 1.1 Red: add tests in `tests/test_bash_hard_deny_scope.py` for allowed deletes in /tmp, blocked /tmp root, `..` and symlink escapes, `working/`/`out/`, link-in-same-command and no allowance without `shared_tmp`; verify they fail
- [x] 1.2 Green: add `HookContext.shared_tmp` and route every scratchpad path check through the roots helper; update the old tests that expected `rm /tmp/...` to block; verify pass

## 2. Text that names a delete

- [x] 2.1 Red: add tests for ccmsg claim/archive/read, the `ccmsg send` subject heredoc, Python script and heredoc docstrings, shell-outs, dynamic code and unparseable code; verify they fail
- [x] 2.2 Green: command-position interpreter regex and the `ast` based Python scan with text fallback; verify pass

## 3. Message and release

- [x] 3.1 Reword the deletion guidance and update the module docstring and README; verify the message test passes
- [x] 3.2 Bump to 4.14.0, `uv lock`, CHANGELOG; verify `uv run pytest -q` and `openspec validate` pass
