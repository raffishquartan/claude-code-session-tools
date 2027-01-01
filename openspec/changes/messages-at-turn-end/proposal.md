## Why

A message that arrives while a session works is shown only when the user types again. So a session that hands work to another waits for the user,
who then has to ask for the message to be handled.

What was checked: `messaging-deliver` runs at session start and with each prompt only. A Stop hook can return `additionalContext`, and Claude then
carries on. Claude Code records that text as a `isMeta` user line, which the 8-digit gate does not read as typed.

## What Changes

- At the end of a turn, messages from other sessions of the same project folder, or of a folder inside it, are given to the session to process, as
  if the user had asked. Permission prompts, blocked actions and the 8-digit gate apply as always.
- With a prompt, such messages are listed as work to do after the user's request.
- Messages from anywhere else are only announced. At the end of a turn the user sees a notice, and the next prompt delivers them as before.
- `CCST_PROJECT_MESSAGES=announce` turns processing off.
- A session belongs to the folder it was started in, whatever folder its shell is in now. One started in a folder inside a project, such as a
  worktree, now gets the project's messages.
- A `claude -p` run is shown only messages addressed to that very run, so it no longer takes them from the project's open session.
- Two messages to a session or project sent in the same second are both delivered. One could be skipped before.
- A digest holds at most ten new messages with shortened subjects, so its rules are never cut off.

## Capabilities

### New Capabilities

- `hooks/project-messages`: which messages a session processes, when, and the limits.

### Modified Capabilities

None.

## Impact

- `hooks/messaging_deliver.py`, `lib/messaging/service.py`, `hooks-bundle.json`, `hook_registry.py`, the `send-session-message` skill, README.
- Decision record: `docs/adr/adr-001-messages-between-sessions.md`.
