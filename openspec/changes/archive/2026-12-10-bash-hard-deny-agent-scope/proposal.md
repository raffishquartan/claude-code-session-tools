## Why

The `bash-hard-deny` hook is meant to constrain what the agent itself runs, not product code it writes for the user. It still blocked work it should not: a `ccmsg send` whose `--subject` contained the word `python` was scanned as an interpreter heredoc, and any Python script file or heredoc whose text merely named `os.remove(` or `rm -rf` (a docstring, a string, a message) was blocked. The block message did not say it concerns what the agent runs, so agents worked around the hook inside product code. Scratch cleanup under `/tmp` was blocked although only the session scratchpad was allowed.

## What Changes

- Deletes whose every target is strictly inside the real `/tmp` (any depth) are allowed, like the session scratchpad. `/tmp` itself, `..` and symlink escapes, and `working/`, `out/` and everything else stay blocked.
- A heredoc counts as fed to an interpreter only when the interpreter is in command position, not when a word like `python` appears in an argument.
- For Python (script files run as `python*`, and `python*` heredocs) the body is parsed: only calls count (`os.remove`, `os.unlink`, `os.rmdir`, `shutil.rmtree`, `.unlink()`, `.rmdir()`, and `os.system`/`subprocess.*` given a delete verb). Text, docstrings and comments that name a delete do not block. Unparseable code, or code using `exec`/`eval`/`getattr` and similar, falls back to the existing text scan.
- The block message states the hook constrains what the agent runs, that product code can still be written with Edit or Write, the `/tmp` exception, and a paste-ready command for the deletion list.
- `ccmsg claim`, `archive` and `read` are covered by tests as never blocked.
- Minor bump 4.13.0 to 4.14.0.

## Capabilities

### New Capabilities
- `hooks/bash-hard-deny-agent-scope`: what the delete checks apply to, the shared `/tmp` allowance, and the block message.

### Modified Capabilities

## Impact

- `src/hooks/bash_hard_deny.py`, `tests/test_bash_hard_deny.py` (expectations that `rm /tmp/...` is blocked), new `tests/test_bash_hard_deny_scope.py`, `README.md`, `CHANGELOG.md`, `pyproject.toml`, `uv.lock`.
- Other sessions' scratchpads under `/tmp` become deletable by any session.
- Bash and node heredocs and script files keep the text scan.
