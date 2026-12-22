## Context

The Stop hook `context_window_warning` reads the transcript for the token count, model id, last
response time and cache lifetime, then asks `model_info` for the window, the display name and the
cache prices. Claude Code v2.1.345+ adds `model` and `context_window.context_window_size` to the
Stop payload (see proposal for the evidence). The hook is registered for `Stop` only
(`src/cc_session_tools/config/hooks-bundle.json`, `hook_registry.py`); it is not registered for
`SubagentStop`, and the transcript parser already skips sidechain entries.

## Goals / Non-Goals

**Goals:** use the payload's window when it is usable; fall back to the table otherwise; say only
what is actually assumed; never crash or print to stderr because of a payload field.

**Non-Goals:** taking token usage from the payload (it has none); changing the thresholds;
scaling thresholds to the auto-compact window; changing `model_info`'s tables or lookups;
registering the hook for other events.

## Decisions

### D1. The usable-window predicate

`_payload_window(stdin_obj, tokens) -> int | None` returns the size only when all hold:

1. `stdin_obj["context_window"]` is a `dict`;
2. its `context_window_size` is an `int` and not a `bool` (`isinstance(v, bool)` is checked first,
   since `True` is an `int`). Floats are rejected, including `1000000.0`: Claude Code emits an
   integer, and a float means a different producer or corruption;
3. `tokens <= size <= 10_000_000`.

Anything else (missing, `null`, string, list, zero, negative, below the tokens used, above the cap)
returns `None` and the table is used. No message, no stderr, no exit code change.

Bounds, with reasons:

- Lower bound = the tokens already used. A window smaller than the measured context is
  inconsistent with it and the percentage would exceed 100, so the figure is not used. One real
  edge: a user-set `CLAUDE_CODE_MAX_CONTEXT_TOKENS` below the current context makes the hook fall
  back to the table (possibly 1M), which shows a lower percentage. Rare, and accepted. Because the function is only reached at >= 150,000 tokens, this also
  excludes every tiny value. Equal is allowed (100%).
- Upper bound 10,000,000: ten times the largest window in use today. It stops a corrupt or
  hostile value (for example `10**30`) producing a nonsense `0%` of an absurd label, while leaving
  headroom for larger future windows without a code change. Python ints do not overflow, so the
  cap is about a sane message, not safety.

The predicate takes `tokens` as an argument so the hook keeps parsing the transcript first, as now.

### D2. Precedence and wording

| Table knows the model | Payload window usable | Window used | Message |
|---|---|---|---|
| yes | yes | payload | known form (`_reason`), unchanged text |
| yes | no | table | known form, today's behaviour |
| no | yes | payload | new "reported window" form (`_reason_reported`) |
| no | no | table (200k default) | assumed-window form (`_reason_unknown`), unchanged |

When the payload and the table disagree for a known model, the payload wins and the message does not
mention the disagreement: for a model Claude Code recognises, its figure follows the session's
configuration (1M disabled, `[1m]`, a token cap), the table is a fallback, and an extra clause in
lines the assistant must echo is noise. The table is not "wrong" in that case and needs no fix.

The payload figure is not a fact in every case. The model-config docs ("Context window for a pinned
model ID") say an id Claude Code cannot match gets 1M, Claude Code's own assumption, and that it
"can't detect a lower limit that the gateway or the server behind it enforces". So the messages
attribute the window ("the window Claude Code reports") instead of asserting it, in both the
instruction and the visible line.

The new `_reason_reported` form for an unknown model with a usable payload window:

- instruction with a model id: `The context window has passed {k}k tokens - about {pct}% of the
  {label}-token window Claude Code reports for {model}. That model is not in ccst's model table, so
  the cost figures use default prices. THIS IS A WARNING ONLY - ...` (same continuation sentence as
  the other forms);
- instruction with no model id: `The context window has passed {k}k tokens - about {pct}% of the
  {label}-token window Claude Code reports; no model id was recorded, so the cost figures use default
  prices. THIS IS A WARNING ONLY - ...`;
- visible line: `'{emoji} CONTEXT ({now}, cached till {expiry}): ~{k}k tokens - ~{pct}% of the
  {label}-token window Claude Code reports ({model}). ~${cost}/turn cache reads assumes the default
  ${price}/MTok cache-read price and ~${cold}/turn uncached assumes the default ${cold_price}/MTok
  cache-write price. This is a nudge, not a limit - keep going; /compact {when}. {REMEDIATION_HINT}'`,
  where `{model}` is `no model id was recorded` with no id and the hint is omitted with no id (there
  is nothing to add to the table);
- the override line, unchanged.

It contains no `ASSUMED`, `may be much larger` or `unreliable`. With an id it keeps the remediation
hint, because the name and prices are still missing from the table. `{model}` uses the existing
`_model_phrase` sanitiser.

### D3. Which model id

- The table lookup (known/unknown, display name, prices) keeps using the transcript's last real
  assistant model id. That is the model that produced the measured tokens, its id format is the one
  the table is keyed on (the API's `message.model`), and a Stop event follows a response, so in
  practice it is the current model. Switching to the payload id would downgrade a known model to
  unknown whenever the two formats differ (`[1m]`, provider or gateway ids), which is worse.
- Only when the transcript id is empty does the hook use the payload's `model` (a non-empty `str`),
  after removing one trailing `[1m]` in any letter case (the docs accept any casing), for the
  lookup. The message quotes the id as looked up.
- The payload window is used even when the two ids differ: the window describes the session, and a
  format difference is the usual cause of a mismatch.
- `model_info._canonical` is not changed to strip `[1m]`: transcripts never carry it, and the
  stripping is needed only for the payload fallback, so it lives in the hook.

### D4. Thresholds and percentage

The 150k/200k thresholds stay absolute token counts. The percentage is of the reported window
(`context_window_size`), not of the auto-compact window, which the docs say can be smaller and which
the payload does not give. The spec states this.

### D5. Events

Only `Stop` runs this hook. For `SubagentStop` the payload's `model` would be the subagent's model,
which is one reason not to register it there; nothing changes for other events.

### D6. Robustness

`json.loads` of stdin can return a list, number or string; `stdin_obj.get` would then raise and the
dispatcher lets the AttributeError out as a traceback. The hook treats any non-dict as `{}` (silent
exit, as for an empty payload). A non-string `transcript_path` is treated as absent (silent exit),
and a `session_id` that is not a non-empty string falls back to the transcript's stem. All payload
reads are type-checked; a bad field falls back silently. The added work is a few dict lookups: no import, no I/O.

### D7. Window label

`_window_label` floors to whole millions, so `1_500_000` would read `1M`, and `999_600` reads
`1000k`. Payload sizes need not be round (`CLAUDE_CODE_MAX_CONTEXT_TOKENS`), so: round to whole
thousands `k` first, then show `{k // 1000}M` when `k % 1000 == 0`, else `{k}k` (`1500k`, `400k`,
`200k`; `999_600` and `1_000_400` both `1M`). Existing labels (`1M`, `200k`) are unchanged.

## Attacks tried

- **`True` as the size**: `isinstance(True, int)` is true; rejected by checking `bool` first.
- **`1000000.0`**: rejected (int only); falls back to the table, which for a known 1M model gives the
  same answer anyway.
- **String `"1000000"`**: rejected; no coercion, a string means a different producer.
- **Size 0 / negative**: below the tokens used, rejected; also prevents a division by zero in
  `_pct_of_window`.
- **Size below tokens used (for example 200,000 at 250,000 tokens)**: rejected, table used. If the
  table also gives 200k the message shows 125%, which is today's behaviour for that case and out of
  scope.
- **`10**30`**: above the cap, rejected.
- **`context_window` is a list, string, `null`, or missing**: rejected.
- **Whole stdin is `[]` or `"x"`**: today crashes with AttributeError (exit 1 with a traceback);
  now silent exit 0. Covered by a test.
- **Payload model is hostile (`a'b\n`)**: only used when the transcript id is empty, and always passes
  through `_model_phrase`, so the quoted lines stay intact.
- **Payload model is not a string (number, dict)**: ignored, transcript id (empty) stays.
- **No model id anywhere, usable window**: reported form without an id: says `no model id was
  recorded`, never "that model is not in the table", and gives no hint to add an id that does not
  exist (review finding 4).
- **Unknown id reported as 1M by Claude Code's own default** (review finding 5): the figure may be a
  guess; the wording attributes it to Claude Code in both lines, so it is not presented as fact.
- **`claude-opus-4-6[1M]`**: stripped case-insensitively.
- **`transcript_path: 123`** / **`session_id: 123`**: silent exit / stem fallback, no TypeError.
- **`999_600` window**: `1M`, not `1000k`.
- **`[1m]` on a known model id in the payload (`claude-opus-4-6[1m]`) with an empty transcript id**:
  stripped for the lookup, so it is Opus 4.6 with the payload window.
- **`claude-haiku-4-5` in the transcript, payload says 1M**: payload wins (the session is really 1M);
  known-form message shows 1M. Correct per D2.
- **Known 1M model, `CLAUDE_CODE_DISABLE_1M_CONTEXT=1`, payload 200,000, tokens 180,000**: 90% of
  200k, which is the real situation; today it says 18% of 1M.
- **Old Claude Code (< 2.1.345)**: no field; table, as today. Existing tests (no payload field) keep
  passing unchanged.
- **Could the payload window make the hook fire earlier or later?** No: firing depends only on the
  absolute tokens.
- **Subagent-style id in the transcript**: sidechain entries are skipped already; a main-session id
  is used. A test pins that a payload `model` does not replace a non-empty transcript id.

## Risks / Trade-offs

- The payload window is trusted over the table. If Claude Code reports a wrong figure the message
  carries it; the bounds catch only implausible values. For an id Claude Code does not recognise, its
  figure is its own default (1M), and it cannot see a lower limit enforced by a gateway. Accepted:
  the table's 200k default is a guess too, and the message attributes the window to Claude Code
  rather than asserting it.
- The third message form adds a branch to keep in step with the other two; tests pin its wording.

## Migration Plan

None. Behaviour changes only when Claude Code sends the field; older versions get today's output.

## Review disposition (2026-12-22 review)

All ten findings were accepted: MODIFIED blocks for the 1M, Mythos 5.1 and unknown-default
requirements and the cache-expiry requirement; "no usable `context_window`" qualifiers; a defined
no-id reported form; rationale corrected to "Claude Code reports"; case-insensitive `[1m]`; the
near-million label; non-string `transcript_path`/`session_id` handling; a task per scenario; and the
CHANGELOG lists the fixes under `### Fixed` and the wording under `### Changed`. The capability
Purpose line of `context-window-model-recognition` ("from the model id recorded in the session
transcript") cannot be changed by a delta; it is edited by hand after the archive sync. Nothing was
declined.
