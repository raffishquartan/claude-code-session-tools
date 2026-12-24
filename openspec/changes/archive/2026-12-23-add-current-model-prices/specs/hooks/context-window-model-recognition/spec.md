## ADDED Requirements

### Requirement: The December 2026 models are recognised
`claude-fable-5-2`, `claude-mythos-5-2`, `claude-opus-5-6`, `claude-sonnet-5-6` and `claude-haiku-5-5`
SHALL be known models with a 1,000,000-token window, their display names and their published cache
prices. For Haiku 5.5 the prices SHALL be those for prompts over 100,000 tokens, the only ones a
context warning can meet.

#### Scenario: A Sonnet 5.6 session
- **WHEN** the model id is `claude-sonnet-5-6`
- **THEN** the warning names Sonnet 5.6, uses a $0.10 cache-read price and does not call the model
  unrecognised

## MODIFIED Requirements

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
