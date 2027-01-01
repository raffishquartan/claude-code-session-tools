## Context

See `docs/adr/adr-001-messages-between-sessions.md` for the options, the threat model and what the controls do not stop.

## Decisions

**D1. The sender's folder comes from its transcript.** The project name in a message is a label: a repository and a project folder can share it. The
folder in which the sending session started is read from its transcript, and resolved to the folder directly under a session root. No transcript
means "elsewhere". The receiving session's own folder is read the same way: the hook's `cwd` follows every `cd`.

**D2. One continuation per turn.** With `stop_hook_active` the hook does nothing. That is stricter than Claude Code's own cap of eight, which
starts again at each tool call. A message that arrives during the continuation waits for the next turn.

**D3. Other messages stay unread at the end of a turn.** Marking them read would hide them from the next prompt, and passing them to the session
would cost a model call only to announce them. The user is shown them once. The ids already shown are kept in the session's cursor rows.

**D4. Five messages per turn.** The rest stay unread for the next turn.

**D5. `claude -p` runs process nothing**, and leave project messages unread. Such a run has one task and nobody to report to. Claude Code sets
`CLAUDE_CODE_ENTRYPOINT=sdk-cli` in them even when they inherit another value; this was checked with a real run.

**D6. No waking of idle sessions.** It was tested elsewhere and works, and the user does not want it for now.

**D7. Messages are marked read last, all in one transaction.** A failure before that leaves them waiting. Steps after it cannot lose them.

**D8. The rules come before the messages, and the text stays under 10,000 characters.** Beyond that Claude Code shows a session only the first
2,000, and a long subject from anywhere could push out the rules.

## Risks

- A turn can go on after the user thinks it is over. The terminal shows the hook's text, and the reply names the messages.
