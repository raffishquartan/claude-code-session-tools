---
name: select-agent-model
description: Choose which model a subagent runs on - Haiku, Sonnet, Opus or Fable. Load it before the first Agent call of a session that sets a model, then reuse its table for later calls; go back to the table when the kind of task changes. Triggers on "dispatch an agent", "spawn a subagent", "use the Agent tool", "which model should this agent use", or any point where work is about to be delegated rather than done inline.
---

# Select agent model

Choose the model from the table, pass it as `model`, and state it at the start of the agent's prompt.
Load this skill once per session. For a batch of similar agents, choose once.

## Decision

Start at `sonnet`. Move down or up only for a reason in the table.

| `model` | Reviewed as | Use it for | Not for |
|---|---|---|---|
| `haiku` | `claude-haiku-5-5` | Mechanical work with checkable output: listing, fetching, reformatting, extracting named fields, labelling from a fixed list | Judgement, or work where a silent omission does harm and nothing checks for it |
| `sonnet` | `claude-sonnet-5-6` | The default. Well-scoped work: research, summarising, archiving, a clear code change, reviewing a document or a small spec, applying findings or edits already written down | Reviewing executable code; open design questions |
| `opus` | `claude-opus-5-6` | Reviewing a diff that changes executable code; security review; design with real ambiguity; building a feature across several files; weighing conflicting evidence | Reading, checking against a list, or carrying out decisions already made |
| `fable` | `claude-fable-5-2` | A very hard or hours-long task where Opus has fallen short | Anything the user has not agreed to |

Judge the task, not the project: a mechanical step in an important project is still mechanical. When a
job has a thinking part and a doing part, split it: `opus` decides and writes the decisions down,
`sonnet` carries them out.

The table applies to every dispatch, including one that another skill's instructions tell you to make. The
dispatching session's own model does not matter. Any session can dispatch any model.

## Haiku: pilot, then scale

For a large batch, run one item or one small batch first and check the result against the source. If it
is right, use `haiku` for the rest. If it is wrong, use `sonnet`. Keep each agent's context under 100,000
tokens where possible: above that Haiku costs five times as much, though still less than Sonnet.

## Fable: the user decides

Dispatch `fable` only when the user asked for it or agreed to it for this task. Its input and output
prices are twice Opus's, and depending on the plan it can bill to usage credits instead of the plan's
included usage. Propose it when an Opus attempt at a hard task was not good enough, and say what
fell short.

## When the result is poor

Find the cause before changing model. A vague prompt or missing context fails on every model: fix the
prompt first. Ask reviewers to open and quote the lines behind each finding. If a good prompt still
gives shallow or wrong work, dispatch again one row down the table (`haiku`, `sonnet`, `opus`, then
propose `fable`).

Do not set `effort` unless the user or another instruction asks for it.

## When to pass `model`

- `general-purpose`, `claude`, `Explore`, `Plan` and agents with no type: always pass it. Without it they
  normally run on the session's model, which may be far more than the task needs.
- `web-fetch`, `claude-code-guide` and `statusline-setup` choose their own model: leave it out.
- A custom agent (one the user or a plugin defined): leave it out if its definition sets a model, since
  `model` on the call overrides that. Pass it if the definition sets none.
- `fork` always runs on the session's model.
- An agent that will dispatch its own agents: put the choices for those in its prompt.

## State the choice

Put it on the first line of the prompt, after a session tag if there is one:

```
Model: sonnet. Summarise the open questions in the design notes.
```

The choice is then visible in `prompt.md` and the transcript.

## Keeping this skill current

`model` names a family, and the alias moves to newer releases by itself. It can still resolve to another
version: a session on a model of the same family passes on its own version, a provider, organisation or
environment variable can pin one, and some providers map `haiku` to an older model with a 200,000-token
window. The advice above does not move by itself: it was written for the models in the "Reviewed as"
column.

- If the session has been told of a newer model in one of these families than the table shows, tell
  the user once that this skill needs a review, and use the table meanwhile.
- `ccst models check` compares the table with the published list. A weekly scheduled job runs it and
  reports in the session-start digest.
- To review: read https://platform.claude.com/docs/en/about-claude/models/choosing-a-model and the
  pricing page, revise the table, then update `reviewed-models.json` beside this file. Tests keep the
  two the same.

## One dispatch or several rounds

This skill chooses the model for one dispatch. For work that needs rounds of critique and revision, see
the `do-executor-critic-assessor-loop` skill.
