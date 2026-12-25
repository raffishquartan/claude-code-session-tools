## Why

The 8-digit gate can let a gated call through, and a code is not tied to what it approves:

- Claude Code runs the call when a PreToolUse hook times out or crashes, unless the hook sets `onFailure: "block"`. The gate is
  registered with a 10 second timeout and sends a network notification before it answers.
- Enforcement is opt-in (`CCST_ENFORCE_8DIGIT=block`); the default only warns. Malformed hook input is allowed.
- Any gated tool can use any fresh code, and the offer need not say what is being approved.
- Replay is detected from the parent transcript, which never records a subagent's calls, so subagents can reuse a code.

## What Changes

- **BREAKING**: enforcement is the default. Only `CCST_ENFORCE_8DIGIT=warn` warns.
- **BREAKING**: a code approves only the actions whose approval lines appear beside it. The gate prints the line for each call.
- Malformed or unexpected input blocks while enforcing.
- The registration sets `onFailure: "block"`.
- Each use of a code is recorded in SQLite, so one code runs each listed action once, across sessions and subagents.
- A tool result is no longer mistaken for the user's latest message.

## Capabilities

### New Capabilities

- `hooks/confirm-8digit-gate`: when a gated call runs, what a code approves, and how the gate behaves when it cannot decide.

### Modified Capabilities

## Impact

`src/hooks/confirm_8digit.py`, `src/hooks/transcript.py`, new `src/hooks/gate_ledger.py`, `config/hooks-bundle.json`, the
`generate-8digit-code` skill, README and docs. Major version bump. `onFailure` needs Claude Code 2.1.295 or later.
