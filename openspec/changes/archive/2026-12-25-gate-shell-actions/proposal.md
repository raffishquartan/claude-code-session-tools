## Why

The confirmation gate acts on tool names only. A shell command that publishes to a protected
branch, publishes a release, deletes cloud data, shares something outward or edits the gate's own
settings runs without any code. Usage analysis showed that prose rules in permission settings do
not stop these: a hook that approves every command means they are never reviewed.

## What Changes

- The gate can also require a code for a shell command, by the kind of action it performs:
  `publish` (push to a protected branch, tag or release push, pull request merge, release or
  package publication), `cloud-delete` (deleting stored data or cloud resources), `sharing`
  (visibility, collaborators, branch protection, public or cross-account access) and `gate-config`
  (changing the gate's own settings, hooks, records or installation).
- Kinds are switched on with `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS`; none is on by default.
  Protected branch names come from `CCST_GATE_PROTECTED_BRANCHES` (default `main,master`).
- `gate-config` also covers file-writing tools aimed at those files.
- The approval line for such a call names the kind, what the command does, the command and the
  folder it runs in.
- New `ccst gate pre-push` for use as a git pre-push hook: it refuses a push by a Claude Code
  session to a protected branch or tag unless the gate approved a publish action for that session
  and repository shortly before.
- `ccst hooks install` sets `onFailure: block` when shell actions are on, and `ccst doctor` fails
  on an unknown kind.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/confirm-8digit-gate`: codes can be required for shell actions, not only tool names.

## Impact

`src/hooks/confirm_8digit.py`, new `src/hooks/shell_actions.py`, a small read-only addition to the
`bash-hard-deny` scanner, `hooks_install.py`, `doctor.py`, `ccst.py`, `gate_verify.py`, docs.
Nothing changes for an installation that sets neither new variable.

The gate reads command text. It stops mistakes, not a determined program: a script in another
language, or a tool this list does not know, can still act. The push hook narrows that for git;
server-side branch rules are the only control that holds against the holder of the access token.
