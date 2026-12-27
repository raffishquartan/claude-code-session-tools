# Agent usage rules in the managed `agents` section

## Why

The managed `agents` section says where a subagent's files go and how to pick its model, but not when a subagent is worth
dispatching, whether to wait for it, or how many to run at once. Without that, a session can start many long-running
agents together. Each one re-reads its whole context on every turn, so they use up the usage allowance many times faster
than one agent would. An installer who wants these rules has to write and maintain them by hand.

## What Changes

- The `agents` section gains three short parts, after the existing text:
  - **When to use agents**: which work to delegate, which to keep inline, and what a dispatch costs.
  - **Foreground and background**: when to use each, and not to poll.
  - **Running agents in parallel**: send independent agents in one message, with at most 3 long-running agents in flight
    unless the user says otherwise.
- The existing text of the section, its heading and its markers do not change.
- README: the section's row in the table of sections. CHANGELOG and version 6.7.1.

## Capabilities

### Modified Capabilities

- `install/claude-md-fragment`: a new requirement for the content above.

## Impact

- `src/cc_session_tools/lib/claude_md_install.py`, its tests, README, CHANGELOG, version.
- Every installer's `~/.claude/CLAUDE.md` gets a longer `agents` block at the next sync. A block that the user edited by
  hand is handled by the existing drift rules.
