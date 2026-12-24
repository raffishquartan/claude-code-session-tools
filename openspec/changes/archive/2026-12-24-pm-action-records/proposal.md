# Proposal

## Why

Actions live on the session task list, which other machines and close-out do not see as project data.

## What Changes

- `actions` joins the record standard, with checks and duplicate warnings in adopted projects.
- A `pm-task-redirect` hook refuses `TaskCreate` in an adopted project and gives the command.
- `ccst pm adopt` prints guidance for the project's CLAUDE.md.

## Capabilities

### New Capabilities
- `hooks/pm-task-redirect`: the redirect.

### Modified Capabilities
- `cli/pm-record-checks`: actions.

## Impact

New PreToolUse hook on TaskCreate; silent outside adopted projects. Minor version.
