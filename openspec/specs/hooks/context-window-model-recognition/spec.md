# hooks/context-window-model-recognition Specification

## Purpose

Defines how the context-window warning identifies the running model's window size, display name
and cache prices: the window from the figure Claude Code reports in the hook input when it is
plausible, otherwise from the table entry for the model id recorded in the session transcript; the
name and prices from that table. Its "percent of window" message is then accurate for current
models and honest about what is assumed for unknown ones.

## Requirements

### Requirement: Current models are measured against their real context window
When the hook input reports no usable window, the context-window warning SHALL measure usage against
the 1,000,000-token window that `model_info.context_window` gives for each of these model ids:
`claude-sonnet-5-5` (Sonnet 5.5), `claude-opus-5-5` (Opus 5.5) and `claude-fable-5-1` (Fable 5.1),
in addition to the ids it already recognises. The names apply whatever the window's source.

#### Scenario: A Sonnet 5.5 session is reported against a 1M window
- **WHEN** a session whose last assistant message reports model `claude-sonnet-5-5` is at 266,000
  tokens when the warning fires, and the hook input reports no usable window
- **THEN** the message says about 27% of the 1M-token window and names Sonnet 5.5, and does not
  describe the model as unrecognized

#### Scenario: Opus 5.5 and Fable 5.1
- **WHEN** the model id is `claude-opus-5-5`, or `claude-fable-5-1`
- **THEN** the table window is 1,000,000 tokens and the names are Opus 5.5 and Fable 5.1

#### Scenario: A reported 200k window on Sonnet 5.5
- **WHEN** the model is `claude-sonnet-5-5`, the context is 180,000 tokens and the hook input reports
  200000 (for example with 1M context disabled)
- **THEN** the message names Sonnet 5.5 and says about 90% of the 200k-token window

### Requirement: A dated snapshot of a known model resolves to that model
A model id consisting of a known id followed by a hyphen and an eight-digit date SHALL resolve to
the same window, name and price as the known id.

#### Scenario: Dated Sonnet 5.5 snapshot
- **WHEN** the model id is `claude-sonnet-5-5-20261001`
- **THEN** it is treated as Sonnet 5.5: the same window, name and price as `claude-sonnet-5-5`

#### Scenario: A dated snapshot of an unknown model stays unknown
- **WHEN** the model id is `claude-sonnet-5-9-20261001`
- **THEN** `is_known` is false and the window is 200,000 tokens

### Requirement: An unknown model id keeps the conservative default
A model id that is neither known nor a dated snapshot of a known id (including one that only
begins with a known id, carries any other suffix, or is empty) is unknown. `model_info.is_known`
SHALL return false for it and `model_info.context_window` SHALL return 200,000 tokens. When the hook
input reports no usable window the warning uses that window, which is an assumption, and SHALL
present it as one.

#### Scenario: A near-miss id is not matched by prefix
- **WHEN** the model id is `claude-sonnet-5-9`
- **THEN** the window is 200,000 tokens and `is_known` is false

#### Scenario: An empty id
- **WHEN** the model id is the empty string
- **THEN** the window is 200,000 tokens and `is_known` is false

#### Scenario: Known ids are known
- **WHEN** the model id is `claude-sonnet-5-5`, or a dated snapshot such as `claude-sonnet-5-5-20261001`
- **THEN** `is_known` is true

### Requirement: The cost estimate uses each model's published cache-read price
The context-window warning's per-turn cache-read cost estimate SHALL multiply the context tokens by
the model's published cache-read price (not a fixed fraction of its input price), and SHALL use
$0.50 per million tokens for an unknown model, saying so in the message.

#### Scenario: Fable 5.1's lower cache-read rate
- **WHEN** the warning fires at 400,000 tokens on `claude-fable-5-1` (cache reads $0.25 per million)
- **THEN** the estimate is $0.10 per turn

#### Scenario: Sonnet 5.5
- **WHEN** the warning fires at 500,000 tokens on `claude-sonnet-5-5` (cache reads $0.10 per
  million)
- **THEN** the estimate is $0.05 per turn

### Requirement: Mythos 5.1 is measured against its real context window
When the hook input reports no usable window, the context-window warning SHALL measure
`claude-mythos-5-1` against the 1,000,000-token table window, and SHALL name it Mythos 5.1 whatever the
window's source.

#### Scenario: A Mythos 5.1 session
- **WHEN** the model id is `claude-mythos-5-1`
- **THEN** the table window is 1,000,000 tokens and the name is Mythos 5.1

### Requirement: The warning says plainly when the window is assumed
When the model id is unknown and the hook input reports no usable window (so the window comes from
the table's default), the context-window warning SHALL, in both its instruction text and its
visible nudge line: contain the word `ASSUMED` and the phrase `may be much larger`; quote the model id
the hook saw in backticks (or say `no model id was recorded` when it is empty), with every character
outside `A-Z a-z 0-9 . _ : < > [ ] -` replaced by `?`; mark the percentage `unreliable`; and say the
dollar estimate `assumes the default $0.50/MTok cache-read price` and the window `200k`, both
derived from the same values the hook uses. The visible nudge line SHALL also name
`src/hooks/model_info.py` as the file to update and give `uv tool upgrade claude-code-session-tools`
(installed from PyPI with uv) and `uv tool install --reinstall <path to your checkout>` (local
checkout) as the ways to refresh the installed ccst, without any personal path. Neither text SHALL
describe the window as that of "an unrecognized model". The message for a known model SHALL be
unchanged.

#### Scenario: An unknown id
- **WHEN** the warning fires at 162,000 tokens on model `claude-sonnet-9-9` with no usable reported
  window
- **THEN** both texts contain `` `claude-sonnet-9-9` ``, `ASSUMED`, `may be much larger`,
  `unreliable` and `assumes the default $0.50/MTok cache-read price`; the estimate is ~$0.08/turn;
  the visible line contains `src/hooks/model_info.py`, `uv tool upgrade claude-code-session-tools` and
  `uv tool install --reinstall`; neither text contains "unrecognized model" or "unrecognised model"

#### Scenario: An unknown id with an unusable reported window
- **WHEN** the model id is unknown and the payload reports `context_window_size` `"1000000"`
- **THEN** the message uses the assumed-window wording

#### Scenario: A dated snapshot of an unknown id
- **WHEN** the model id is `claude-sonnet-9-9-20261001` and no usable window is reported
- **THEN** the message quotes that exact string and uses the assumed-window wording

#### Scenario: An empty model id
- **WHEN** a real (non-synthetic) assistant entry has usage but an empty or missing model, and the
  hook input has neither a usable `model` nor a usable `context_window`
- **THEN** the message uses the assumed-window wording and says `no model id was recorded`

#### Scenario: A hostile model id
- **WHEN** the model id contains a single quote, a backtick or a newline
- **THEN** those characters appear as `?` in the message, so the quoted lines stay intact

#### Scenario: A known model is unchanged
- **WHEN** the warning fires on `claude-sonnet-5-5`
- **THEN** the message equals the existing concise known-model form exactly and contains no `ASSUMED`

#### Scenario: Remediation text has no personal data
- **WHEN** the remediation hint is inspected
- **THEN** it contains no `/Users/`, `/home/` or user name

### Requirement: The window comes from Claude Code when it reports one
The context-window warning SHALL measure the percentage against `context_window.context_window_size`
from its hook input when that value is usable, and against `model_info.context_window(<model id>)`
otherwise. The reported window SHALL win over the table when both exist and differ, without the
message mentioning the difference. The percentage is of the reported window, not of the auto-compact
window. The 150,000 and 200,000 token thresholds are unchanged and do not depend on the window.

#### Scenario: Reported window on a known model differs from the table
- **WHEN** the transcript model is `claude-opus-4-6` (1M in the table), the payload reports
  `context_window_size` 200000, and the context is 180,000 tokens
- **THEN** the message is the known-model form and says about 90% of Opus 4.6's 200k-token window

#### Scenario: Reported window equal to the table
- **WHEN** the transcript model is `claude-sonnet-5-5`, the payload reports 1000000, and the context
  is 266,000 tokens
- **THEN** the message equals the one produced with no payload field

#### Scenario: No reported window
- **WHEN** the payload has no `context_window` field
- **THEN** the window comes from the table, exactly as before this change

#### Scenario: Thresholds ignore the window
- **WHEN** the context is 140,000 tokens and the payload reports 150000
- **THEN** the hook stays silent

#### Scenario: A payload shaped like Claude Code's
- **WHEN** the hook input carries `session_id`, `transcript_path`, `cwd`, `prompt_id`,
  `permission_mode`, `effort` (an object), `hook_event_name` `Stop`, `stop_hook_active` false,
  `last_assistant_message`, `background_tasks`, `session_crons`, `model` and
  `context_window: {"context_window_size": 1000000}`, and the transcript is above 150,000 tokens
- **THEN** the hook emits a block decision whose percentage is of the 1M window

### Requirement: Only a plausible reported window is used
A reported window SHALL be usable only when `context_window` is an object and `context_window_size`
is an integer (not a boolean, float or string) no smaller than the context tokens already used and
no larger than 10,000,000. An unusable or missing value SHALL fall back to the table silently: no
stderr output and no change to the exit code.

#### Scenario: Unusable reported values fall back silently
- **WHEN** `context_window` is missing, `null`, a list or a string, or `context_window_size` is
  missing, `null`, `true`, `1000000.0`, `"1000000"`, `0`, negative, smaller than the tokens used, or
  greater than 10,000,000
- **THEN** the window comes from the table, the hook exits 0 with a warning on stdout, and nothing is
  written to stderr

#### Scenario: Reported window equal to the tokens used
- **WHEN** the context is 200,000 tokens and the payload reports 200000
- **THEN** the reported window is used and the percentage is 100%

### Requirement: Malformed hook input never crashes the hook
Hook input that is valid JSON but not an object, or whose `transcript_path` is not a string, SHALL
make the hook exit 0 silently. A `session_id` that is not a non-empty string SHALL be replaced by the
transcript file's stem.

#### Scenario: A non-object hook input
- **WHEN** the hook input is valid JSON but not an object (for example `[]` or `"x"`)
- **THEN** the hook exits 0 silently

#### Scenario: A non-string transcript path
- **WHEN** `transcript_path` is `123`
- **THEN** the hook exits 0 silently

#### Scenario: A non-string session id
- **WHEN** `session_id` is `123` and the transcript is above 150,000 tokens
- **THEN** the override lookup uses the transcript file's stem and the warning fires

### Requirement: The window label is exact
The warning SHALL round the window to whole thousands, then label it `<n>M` when that is a whole
number of millions and `<n>k` otherwise.

#### Scenario: A window that is not a whole number of millions
- **WHEN** the payload reports 1500000
- **THEN** the message names a `1500k`-token window, not `1M`

#### Scenario: Near-million sizes
- **WHEN** the window is 999,600 or 1,000,400
- **THEN** the label is `1M`

#### Scenario: Existing labels are unchanged
- **WHEN** the window is 1,000,000 or 200,000
- **THEN** the labels are `1M` and `200k`

### Requirement: An unknown model with a reported window states only the prices as assumed
For an unknown model id with a usable reported window, the warning SHALL measure against that window,
SHALL NOT contain `ASSUMED`, `may be much larger` or `unreliable`, and SHALL attribute the window to
Claude Code (`window Claude Code reports`) in both texts. Both texts SHALL quote the model id as the
assumed-window form does. The visible line SHALL state the default cache prices and keep the
remediation hint.

#### Scenario: An unknown id with a reported 1M window
- **WHEN** the warning fires at 162,000 tokens on model `claude-haiku-9` and the payload reports
  1000000
- **THEN** both texts contain `` `claude-haiku-9` ``, `16%`, the `1M`-token window and
  `window Claude Code reports`; the visible line contains
  `assumes the default $0.50/MTok cache-read price`, `~$0.08/turn` and `src/hooks/model_info.py`;
  neither text contains `ASSUMED`, `may be much larger` or `unreliable`

### Requirement: A reported window with no model id says so truthfully
When neither the transcript nor the hook input gives a model id and the hook input reports a usable
window, the warning SHALL use the reported-window form, say `no model id was recorded`, SHALL NOT say
the model is missing from ccst's table, and SHALL omit the remediation hint.

#### Scenario: No model id with a reported window
- **WHEN** the transcript entry and the hook input carry no usable model id and the payload reports
  1000000
- **THEN** both texts contain `no model id was recorded` and `window Claude Code reports`; neither
  contains `not in ccst's model table`, `src/hooks/model_info.py`, `ASSUMED` or `unreliable`

### Requirement: The December 2026 models are recognised
`claude-fable-5-2`, `claude-mythos-5-2`, `claude-opus-5-6`, `claude-sonnet-5-6` and `claude-haiku-5-5`
SHALL be known models with a 1,000,000-token window, their display names and their published cache
prices. For Haiku 5.5 the prices SHALL be those for prompts over 100,000 tokens, the only ones a
context warning can meet.

#### Scenario: A Sonnet 5.6 session
- **WHEN** the model id is `claude-sonnet-5-6`
- **THEN** the warning names Sonnet 5.6, uses a $0.10 cache-read price and does not call the model
  unrecognised
