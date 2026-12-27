## Why

`select-agent-model` was written when there were two sensible choices for a subagent. It names Haiku
and Fable as valid but gives no use for Haiku, and it says nothing needs updating when a model ships.
A review of
how it has been used, and the current model documentation (checked 2026-12-26:
https://platform.claude.com/docs/en/models/overview,
https://platform.claude.com/docs/en/about-claude/models/choosing-a-model,
https://code.claude.com/docs/en/sub-agents), show otherwise:

- With no use given for it, Haiku is hardly ever chosen, and mechanical listing, tagging and
  classifying goes to Sonnet. Haiku 5.5 is documented for that work and has a 1M window. Its input and
  output prices are a twentieth of Sonnet's, or a quarter for prompts over 100,000 tokens.
- Opus earns its price on reviews of executable code: in a direct comparison, a cheaper reviewer made a
  false claim and missed a real bug that Opus found with no false claims. It also gets used to apply
  findings already written down, which Sonnet does.
- Fable costs twice Opus for input and output and can bill to usage credits instead of the plan.
- Loading the skill once per session is enough in practice; it asks to be loaded before every call.
- "Nothing to update" is wrong: the alias moves by itself, but price and capability move with it, so
  the advice goes stale silently. An omitted `model` also makes a general-purpose agent inherit the
  session's model, which the skill does not say.

## What Changes

- Rewrite the skill: a decision table for Haiku, Sonnet, Opus and Fable with what each is for and not
  for; Fable only with the user's agreement; when to load the skill and when it is not needed; what an
  omitted `model` does; how to raise a tier after a poor result.
- Add a record beside the skill of the models it was reviewed against, and the review date.
- Add `ccst models status` (show the record, offline) and `ccst models check` (compare it with the
  published model list and say when the skill needs a review).
- Add a weekly bundled job that runs the check, so the result reaches the session-start digest.
- A test ties the record to the pricing table's `family_fallbacks` (the newest model of each family), so
  moving a fallback to a new model fails the build until the skill is reviewed.

## Capabilities

### New Capabilities

- `skills/select-agent-model`: what the skill must tell a session about choosing a subagent's model.
- `cli/models-command`: the review record, `ccst models status`, `ccst models check` and the weekly job.

### Modified Capabilities

None.

## Impact

`src/cc_session_tools/skills/select-agent-model/`, a new `src/cc_session_tools/lib/model_review.py`,
`cli/ccst.py`, `lib/scheduler/bundled_jobs.py`, tests, README, CHANGELOG, version 6.6.0. One new
outbound request a week to the public documentation site, sending no user data and switched off by the
existing `CCST_NO_UPDATE_CHECK`; the README's statements about outbound requests are corrected.
