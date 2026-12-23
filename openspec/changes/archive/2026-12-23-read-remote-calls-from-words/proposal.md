## Why

The `gh`, `curl` and `wget` rules of `bash-hard-deny` match the raw text of a command, so an ordinary change of
spelling gets past them: `gh api -X "DELETE"`, `curl -sXDELETE`, `curl --json`, `wget --post-data=x`. Git refs can
be removed by commands the branch and push rules do not read, such as `git update-ref -d`.

## What Changes

- `gh`, `curl`, `wget`, `http` and `xh` are also read from parsed words, in every command position.
- `gh repo delete` and `gh release delete-asset` are refused. No other `gh` action is added.
- `git update-ref` with `-d`, `--stdin` or an all-zero value, `git send-pack` that removes a ref, `git branch` whose
  options can only come from `xargs`, and git ref removals in inline Python are refused.
- The raw-text checks stay, so only refusals are added. Minor release 5.8.0.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-remote-calls`: which `gh`, `curl`, `wget`, `http` and `xh` commands are refused.

### Modified Capabilities

- `hooks/bash-hard-deny-branch-force-delete`: other commands that remove a local ref.
- `hooks/bash-hard-deny-remote-branch-delete`: `git send-pack`.
- `hooks/bash-hard-deny-denial-log`: the rule `gh-repo-delete`.

## Impact

`src/hooks/hard_deny_remote.py` (new), `src/hooks/hard_deny_git.py` (new, moved out of `bash_hard_deny.py` without a
change), `src/hooks/bash_hard_deny.py`, `src/hooks/hard_deny_languages.py`,
`tests/test_bash_hard_deny_remote_calls.py` (new), README, CHANGELOG, version files. No pinned outcome changes.
