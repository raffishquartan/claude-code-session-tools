## Why

With the `publish` shell action on, every push to `main` and every pull request merge needs a code. An installation that
works on `main` through reviewed pull requests wants those to run, while tags, releases and package publications still
need a code. Today `publish` is a single switch: turning it off drops the code for releases too, and an empty
`CCST_GATE_PROTECTED_BRANCHES` falls back to `main,master`.

## What Changes

- New `CCST_GATE_BRANCH_PUSHES`: `code` (default, today's behaviour) or `free`. Any other value means `code`.
- With `free`, updating a branch needs no code: a push to a protected branch, `gh pr merge`, `gh repo sync`, and GitHub
  API merges and file commits.
- With `free`, a code is still needed to force-push or delete a protected branch, and for `gh pr merge --admin`, tags,
  releases, workflow runs named like a release, repository dispatches, `gh repo create --push`, package and image
  publications, ref changes through the API, and pushes whose refs or folder cannot be known.
- The `gate pre-push` hook follows the same setting.
- `ccst doctor` reports the setting.

## Capabilities

### Modified Capabilities
- `hooks/confirm-8digit-gate`: which publish actions need a code.

## Impact

`src/hooks/shell_actions.py`, `src/hooks/confirm_8digit.py`, `src/hooks/pre_push.py`,
`src/cc_session_tools/lib/confirm_gate_exceptions.py`, `src/cc_session_tools/lib/doctor.py`, README, CHANGELOG, version
6.5.0 (additive; default behaviour unchanged).
