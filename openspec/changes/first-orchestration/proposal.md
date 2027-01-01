## Why

The first `ccp PROJECT` offered to write a default prompt in which every field reads `<fill in>`, then started. What the project already says about its
regular work (in `CLAUDE.md`, mirror skills, scheduled jobs, earlier sessions) was not looked at, so the user was asked for it or it was missed. A run
started by a program has nobody to ask.

## What Changes

- `ccp PROJECT` without a prompt, or with the untouched default, starts a session that reviews the project, agrees a prompt with the user, writes it, and
  goes on with the orchestration. The `[y/N]` question is gone: nothing is written before the user agrees.
- `ccp run PROJECT` without a prompt uses the default and writes a proposal to `prompts/orchestration.draft.md`.
- While a draft exists, `ccp`, `ccp run` and `ccp status` say so, and the orchestration session offers to go through it.

## Capabilities

### New Capabilities

- `cli/first-orchestration`: the first orchestration of a project, and drafts.

### Modified Capabilities

- `cli/orch-command`: a missing prompt starts a first orchestration.
- `skills/pm-do-project-weekly-orchestration`: a missing profile is worked out from the project before the user is asked.

## Impact

`lib/orch.py`, `lib/orch_run.py`, the orchestration skill, ADR-002, docs. `ccp init` is unchanged.
