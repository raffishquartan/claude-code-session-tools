# Proposal

## Why

Due dates and stale workstreams are seen only when a session is told to look.

## What Changes

- `ccst pm due`: read-only list of overdue and soon-due open deadlines and follow-ups, and of
  workstreams not verified recently, for one project or all of them.
- A session-start hook, `pm-due-digest`, showing a short version for the current project.

## Capabilities

### New Capabilities
- `cli/pm-due`: the command.
- `hooks/pm-due-digest`: the digest.

## Impact

New library module, CLI noun `pm`, hook and bundle entry. Reads project stores only. Minor version.
