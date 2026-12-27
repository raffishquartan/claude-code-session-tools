# Proposal

## Why

The managed `confirm-gate` section of `CLAUDE.md` says when to use an 8-digit code, but not what to do
with everything else. Sessions fill the gap by stopping to ask "shall I go ahead?", which is neither a
code nor a check. The user wants two ways only: a code, or an automatic check followed by the action.

The section also says that there is no default gated list and points at one environment variable, which
covers tool names only and not the shell action kinds the hook can block.

## What Changes

- The section states the two ways to sign off, when each applies, and what to do if a check fails.
- It keeps the rules for a code, and adds that the hook's `APPROVE` line is shown unchanged and that a
  blocked call is never done another way.
- It says what to do when no code unlocks a call, as with a direct `terraform apply`: follow the steps
  the hook prints instead of generating a code.
- It points at `ccst doctor --all` for what is blocked, in place of the environment variable.
- `ccst doctor` gets a `confirm-8digit:gated-tools` line that lists the gated tools. Without it, doctor
  shows only the shell action kinds and the exceptions, and the pointer above is half true.

## Capabilities

### Modified Capabilities
- `install/claude-md-fragment`: the requirement for the `confirm-gate` section.
- `notify/confirm-8digit-gated-tools-config`: a new requirement for the doctor line.

## Impact

- `src/cc_session_tools/lib/claude_md_install.py`, `tests/test_claude_md_install.py`, README.
- `src/cc_session_tools/lib/doctor.py`, `tests/test_ccst_doctor.py`: the new line.
- What the hook blocks does not change: this is guidance text and a read-only check.
- Minor version bump to 6.11.0. Versions 6.8.0 to 6.10.0 are used by open pull requests.
