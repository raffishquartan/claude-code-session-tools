## Why

The context-window warning (`src/hooks/context_window_warning.py`, a Stop hook) works out the
model's window from a hard-coded table in `src/hooks/model_info.py`, keyed on the model id in the
transcript. Claude Code now tells the hook the real figure, so the table is only a guess where a
better source exists.

Evidence:

- The hooks reference (https://code.claude.com/docs/en/hooks, "Common input fields") documents
  `context_window`, an object whose `context_window_size` is "the model's context window in tokens,
  such as `200000` or `1000000`" ("The auto-compact window can be smaller"), and `model`, "ID of the
  model in use, such as `claude-opus-4-8` or `claude-opus-4-6[1m]`". Both are present for
  `PreToolUse`, `PostToolUse`, `PermissionRequest`, `Stop` and `SubagentStop` on Claude Code
  v2.1.345 or later. The docs' Stop example omits both, so they are optional.
- A real Stop payload captured on Claude Code 2.1.355 carries
  `"model": "claude-haiku-5-5", "context_window": {"context_window_size": 1000000}` beside
  `session_id`, `transcript_path`, `cwd`, `hook_event_name`, `stop_hook_active` and others. That
  model id is not in the table, so today the hook would call its window an ASSUMED 200k and say the
  percentage is unreliable, while Claude Code reports 1M.
- The hook input carries no token usage (used tokens and percentages are status-line only), so the
  token count still comes from the transcript. Only the window size comes from the payload.
- https://code.claude.com/docs/en/model-config: the real window depends on things a model-name table
  cannot see: `CLAUDE_CODE_DISABLE_1M_CONTEXT=1` runs 1M-default models at 200K, 4.6 models reach 1M
  only with `[1m]`, gateway and custom ids, `CLAUDE_CODE_MAX_CONTEXT_TOKENS`.
- `model_info.context_window` has one caller in `src/`: the hook. `tests/test_pricing.py` uses only
  the price tables.

## What Changes

- The hook reads `context_window.context_window_size` from its stdin payload and, when it is usable
  (an integer between the tokens already used and 10,000,000), measures the percentage against it.
  Otherwise it falls back to `model_info.context_window`, silently, as today.
- For a model missing from the table, the message measures against the window Claude Code reports
  and says so ("the window Claude Code reports"), states that the prices are defaults, and drops the
  "window ASSUMED / may be much larger / unreliable" wording, which stays for the case with no usable
  payload window. The reported figure is Claude Code's own: for an id Claude Code does not recognise
  it is Claude Code's default (1M per the model-config docs), so the wording attributes it rather
  than calling it a fact. With no model id at all, the message says so and gives no remediation hint.
- When the transcript's last real entry has no model id, the payload's `model` (with a trailing
  `[1m]` in any letter case removed for the table lookup) names the model and picks the prices.
- The window label is exact for sizes that are not whole millions (1,500,000 shows `1500k`, not
  `1M`; 999,600 shows `1M`, not `1000k`).
- A stdin payload that is valid JSON but not an object, or a non-string `transcript_path`, exits 0
  silently instead of crashing with a traceback; a non-string `session_id` falls back to the
  transcript's stem.
- README hook sentence and `model_info` docstring say where the window comes from.
- Patch release 5.4.1.

No interface change: no new flag, setting or output field. The thresholds (150k, 200k absolute
tokens) do not change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/context-window-model-recognition`: the window comes from the hook payload first, the table
  second; the 1M requirements for current models and Mythos 5.1, the unknown-model default and the
  assumed-window wording apply when no usable window is reported; new requirements for the usable
  predicate, malformed input, the window label and an unknown model with a reported window.
- `hooks/context-warning-cache-expiry`: an unknown model keeps the assumed-window wording only when no
  usable window is reported; the default-price statements stay in both forms.
- `hooks/context-window-warning-token-count`: a transcript entry with no model id may take its model
  id from the payload.

## Impact

- Code: `src/hooks/context_window_warning.py` (payload parsing, window choice, a third message
  form, window label), `src/hooks/model_info.py` (docstring only).
- Tests: `tests/test_context_window_warning.py`.
- Docs: README hook list, CHANGELOG 5.4.1, version bump in `pyproject.toml` and `uv.lock`.
- Unchanged: `model_info`'s functions and tables, `tests/test_model_info.py`, `tests/test_pricing.py`,
  the override, the hook registration (Stop only).
