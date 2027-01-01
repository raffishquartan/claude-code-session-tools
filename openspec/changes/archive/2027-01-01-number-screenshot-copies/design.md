## Context

Some users number their replies with a header: a line of 70 `#`, then `RESP<N> - <date>`. They refer to messages by those numbers. The hook
gets `transcript_path`, the session's own record, which keeps its lines through a compaction and a resume.

## Decisions

- **N is the highest header number so far, plus one.** That is the number of the reply to this message. A count of the user's messages would
  differ, because replies to hooks use numbers too.
- **Only a whole header counts**: both lines, in the text of an assistant reply. Text in a code block, in a user's message or from a subagent
  does not.
- **A reply counts once it is finished** (`stop_reason` is `end_turn`), so a message sent while the first one is being written still gets 1.
- **A record of an unknown shape is skipped.** The transcript's format is not documented, and the hook must always give the path.
- **No reply yet gives 1. Replies without a header give no number**, because a 1 there would be the same for every message.
- **Reading has its own limit of one second**, and the copy keeps its three, within the hook's five. A transcript of 42 MB takes 0.05 seconds.
  If it cannot be read, the copy is made without a number: keeping the screenshot matters more than its name.
- **No padding**, as in the header.

## Risks / Trade-offs

- A session that starts to use headers after some replies without one has no number until the first header → rare, and the name still works.
- Identical copies for two messages take space → that is the purpose: one per message.
