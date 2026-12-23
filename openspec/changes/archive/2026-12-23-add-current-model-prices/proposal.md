## Why

Sessions on the current models get a context warning saying the model is not in the table, with cost
figures from default prices. The usage report prices them by family fallback, which is wrong for most
of them. Checked on 2026-12-23 against the official pricing and models pages
(https://platform.claude.com/docs/en/about-claude/pricing,
https://platform.claude.com/docs/en/models/overview), which also show that the Sonnet 5.5 cache-read
price is now $0.10, not the $0.20 in the table.

## What Changes

- Add `claude-fable-5-2`, `claude-mythos-5-2`, `claude-opus-5-6`, `claude-sonnet-5-6` and
  `claude-haiku-5-5` to the context-warning table (1M window, names, cache prices) and to the pricing
  table.
- Correct the Sonnet 5.5 cache-read price to $0.10. Reports over old Sonnet 5.5 usage use the new price.
- Price a Haiku 5.5 message whose prompt (input, cache write and cache read tokens) is over 100,000
  tokens at the higher published rates.
- Family fallbacks move to the newest model of each family.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `cli/usage-model-pricing`
- `hooks/context-window-model-recognition`
- `hooks/context-warning-cache-expiry`

## Impact

`src/hooks/model_info.py`, `src/claude_code_usage/pricing.py`, `src/claude_code_usage/data/pricing.json`,
their tests, CHANGELOG, version 5.9.1.
