## Why

Two guards stop shell commands that are safe. `bash-hard-deny` treats the name of a file such as `calendar-delete-list.sh` as a delete, and
the confirmation gate treats `$D/notes.md` as any file at all, although the line itself says what `D` is. Each wrong refusal costs a retry,
and teaches an agent to look for a way round the guard.

The security review after the rules has the opposite fault. In 14 days of use it gave no verdict for 61 of about 5,700 commands (timeouts
and errors), and all of them ran without a word to the user. The review can also pass the hook's own 45 second limit: each database access
can wait 5 seconds for a lock, before and after a model call of up to 35 seconds.

## What Changes

- The gate works out the value of a variable that the line sets at its start to plain text and then only uses.
- This also closes a gap: `D=~/.claude; echo {} > $D/settings.json` needed no code, and now does.
- In a line that writes a heredoc and runs code, a delete verb that begins a file's name, `-delete` inside a file's name, and `xargs` in front
  of a program that only prints are no longer mentions of a delete.
- A Markdown file written from a heredoc no longer makes the rest of the line suspect, unless another command names it.
- A loop that runs the scripts of the current folder (`./$h`) is allowed when none of them deletes: each is read.
- A command the security review could not check, or gave no verdict on, is put to the user. `CCST_REVIEW_UNAVAILABLE=allow` or `block` changes that.
- Writing the review's records can no longer delay its verdict by more than a second, and the model call gets only the time that is left.
- `ccst doctor` shows both review settings.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/security-review-slim-call`: a failed review asks instead of allowing.
- `hooks/bash-hard-deny-readable-shapes`: text that is not a mention of a delete, and documents written from a heredoc.
- `hooks/confirm-8digit-gate`: written paths held in variables.

## Impact

- `src/hooks/known_values.py` (new), `bash_hard_deny.py`, `bash_security_review.py`, `hard_deny_scan_types.py`,
  `shell_actions.py`, `telemetry.py`; `lib/doctor.py`; `hooks_install.py`.
- A run with nobody to ask (`claude -p`) treats "ask" as a refusal. Such a run sets `CCST_REVIEW_UNAVAILABLE=allow` to keep the former
  behaviour.
