# Design

## Decisions

- **Extend the `agents` section, no new section.** All of it is about dispatching agents, and an installer who removed or
  skipped `agents` has already said they do not want such rules.
- **Advice, not enforcement.** No hook counts agents, so the text does not suggest that one does.
- **A default of 3.** The user can lift it for one request or for the session, and the user or a project can set another
  number, because the weekly orchestration profile already has a "Concurrency cap" of its own. The number is a judgement about cost,
  not a limit of the tool, so the text gives the reason with it.
- **General wording.** It says "the user", names no person, plan or price, and mentions only skills this package ships.
- **Short.** The block is read in every session, so each rule is stated once.
- **Patch version (6.7.1)**, as the user asked: wording only, with no interface change.

## The text

Added after the last paragraph of the section:

~~~markdown
### When to use agents

This part and the two below apply in every session, with or without a session directory.

Dispatch a subagent, without waiting to be asked, for a sub-task that is clear, self-contained
and can be briefed in a short prompt. It keeps the main context free, lets independent work
run in parallel, and leaves a written record.

Work inline instead when the task needs back-and-forth with the user, when it is not yet clear
what success looks like, or when it is only a few quick tool calls. A dispatch has a high
overhead: it is worth it when the task would use more than about 5% of the main context, gains
from running in parallel, or deserves its own record. A skill or instruction that requires a
subagent still applies.

### Foreground and background

Run an agent in the foreground when its result is needed for the next step. Run it in the
background when there is independent work to do meanwhile, or when it will take long and the
session should stay responsive. Never poll a background agent: its completion is notified.

### Running agents in parallel

Dispatch agents that do independent work in a single message, so that they run at the same
time, within the limit below.

By default, keep at most **3 long-running agents** in flight. The user, or a limit the project
states, can set another number. Every running agent re-reads its whole context on every turn,
so N of them use tokens, and any usage allowance, about N times as fast as one.

- "Long-running" means more than about 5 minutes or many turns: bulk processing, migrations,
  large read or shell loops. Short lookups and one-shot reviews do not count.
- With more to run than the limit, start that many in the background and dispatch the next as
  each finishes. Tell the user first, in one line, how many are waiting, that this takes
  longer, and that "run all at once" lifts the limit.
- "Run all at once" or "no throttle" applies to that request, and "no throttle for this
  session" until the session ends. Then dispatch everything without warning again.
- The same limit applies to agents started by a `Workflow` script.
- Prefer fewer, staged long-running agents unless time matters more than usage.
~~~

## Review of this proposal

An independent review found the first wording too strong or incomplete in six places. All were fixed: the default can be
changed, the single-message rule is subject to the limit, staged agents run in the background, "prefer fewer" is about
long-running agents, a skill that requires a subagent still applies, and the rules hold outside `ccd`/`ccr` sessions.
