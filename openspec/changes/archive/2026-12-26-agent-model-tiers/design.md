## Context

The Agent tool takes a family alias, so a dispatch follows new releases without a change here. What
does not follow is the advice about which family suits which task. Prices and models live in
`claude_code_usage/data/pricing.json`, whose `family_fallbacks` names the newest model of each family.
`update_check` already makes one opt-out request a day to PyPI with a generic User-Agent, and bundled
ccsched jobs already deliver their output to the session-start digest.

## Goals / Non-Goals

**Goals:** a use for every family; a notice when the advice is older than the models; no silent failure.

**Non-Goals:** choosing the model automatically; editing the skill automatically; reporting price-only
changes; raising `effort` (the Agent tool reserves that for an explicit request).

## Decisions

- **Source: the documentation page.** It needs no credentials and lists every family, including one
  nobody here has used. The Models API needs a key. Scanning transcripts shows only models already used
  and would miss a new family.
- **Parse one labelled row, strictly.** Any cell that is not `claude-<family>-<n>[-<n>]` makes the
  whole read a failure (exit 4), so a changed page is visible and page text never reaches the terminal.
- **Exit codes 3 and 4.** Python exits 1 on an unhandled error and argparse exits 2, so neither may mean
  "found something" in a job that treats its own codes as success.
- **Record in the skill's folder, as JSON.** It ships with the skill and is read by both command and
  test. The skill text repeats the ids for the reader; a test keeps them equal.
- **Two triggers.** The weekly check tells an installer the skill is old. The pricing-table test stops a
  maintainer shipping a new model without reviewing it.
- **A job, not a hook.** A model ships every few weeks; a hook would cost every session.
- **Reuse `CCST_NO_UPDATE_CHECK`.** Same kind of request and privacy statement; a second variable would
  be one more thing to find.
- **Fable stays the user's decision.** No dispatch in the review used it, so there is no evidence it is
  needed, and its billing can differ from the plan's.
- **Mythos is left out.** It has restricted availability, is not an Agent tool family and is absent from
  the page's current-model row.

## Risks / Trade-offs

- The usage review compared unlike tasks, except in one case, so it gives signals, not a benchmark. The
  skill asks for a pilot batch before large Haiku runs for that reason.
- The page may change shape. The check then exits 4 every week until fixed, and its
  stdout, which the digest shows, says so.
- A check that could not run uses up that week's run. Sweeps happen at session start, when the machine
  is normally online, and a week's delay does no harm.
- The opt-out also silences the up-to-date notice. `ccsched disable agent-model-review-weekly` stops
  only this check; the README says so.
- Some providers map `haiku` to an older model with a 200,000-token window. The skill says so.
