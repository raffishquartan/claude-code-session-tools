## MODIFIED Requirements

### Requirement: Listed models are priced at their published rates
Cost reports SHALL price each token bucket at the following per-million-token rates (Anthropic's
published first-party prices as of 2026-12-23), in the order input / output / 5-minute cache
write / 1-hour cache write / cache read:

| Model ids | Rates (USD per million tokens) |
|---|---|
| `claude-fable-5-2`, `claude-mythos-5-2` | 8 / 40 / 10 / 16 / 0.20 |
| `claude-fable-5-1`, `claude-mythos-5-1` | 10 / 50 / 12.50 / 20 / 0.25 |
| `claude-fable-5`, `claude-mythos-5` | 10 / 50 / 12.50 / 20 / 1 |
| `claude-opus-5-6`, `claude-opus-5-5` | 4 / 20 / 5 / 8 / 0.20 |
| `claude-opus-5`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`, `claude-opus-4-5` | 5 / 25 / 6.25 / 10 / 0.50 |
| `claude-opus-4-1`, `claude-opus-4` | 15 / 75 / 18.75 / 30 / 1.50 |
| `claude-sonnet-5-6`, `claude-sonnet-5-5` | 2 / 10 / 2.50 / 4 / 0.10 |
| `claude-sonnet-5` | 2 / 10 / 2.50 / 4 / 0.20 |
| `claude-sonnet-4-6`, `claude-sonnet-4-5`, `claude-sonnet-4` | 3 / 15 / 3.75 / 6 / 0.30 |
| `claude-haiku-5-5`, prompt of 100,000 tokens or fewer | 0.10 / 0.50 / 0.125 / 0.20 / 0.01 |
| `claude-haiku-5-5`, prompt over 100,000 tokens | 0.50 / 2.50 / 0.625 / 1 / 0.05 |
| `claude-haiku-4-5` | 1 / 5 / 1.25 / 2 / 0.10 |

A message's prompt length is its input, cache write and cache read tokens together.

#### Scenario: Opus 4.7 at the current Opus price
- **WHEN** a message on `claude-opus-4-7` uses 1,000,000 input and 1,000,000 output tokens
- **THEN** its cost is $30 ($5 input + $25 output), not the pre-4.5 Opus price

#### Scenario: Fable 5.1 has a real cost and its own cache-read rate
- **WHEN** a message on `claude-fable-5-1` reads 1,000,000 tokens from the cache
- **THEN** its cost is $0.25, and no pricing warning is logged for it

#### Scenario: Opus 5.5 and Sonnet 5.5
- **WHEN** a message uses 1,000,000 input and 1,000,000 output tokens on `claude-opus-5-5`, or on
  `claude-sonnet-5-5`
- **THEN** the cost is $24 for Opus 5.5 and $12 for Sonnet 5.5

#### Scenario: Haiku 5.5 over the prompt threshold
- **WHEN** a message on `claude-haiku-5-5` reads 100,001 tokens from the cache
- **THEN** its cache read is priced at $0.05 per million tokens, and at $0.01 when it reads 100,000

### Requirement: An unlisted id in a known family is priced as that family's newest model, visibly
A model id with no row (directly or as a dated snapshot) that contains `claude-fable-`,
`claude-mythos-`, `claude-opus-`, `claude-sonnet-` or `claude-haiku-` SHALL be priced as that
family's newest listed model (`claude-fable-5-2`, `claude-mythos-5-2`, `claude-opus-5-6`,
`claude-sonnet-5-6`, `claude-haiku-5-5` respectively), and the cost report SHALL log a warning
naming each such id and the model whose price it used.

#### Scenario: A future Opus id
- **WHEN** a report includes messages on `claude-opus-9`
- **THEN** they are priced as `claude-opus-5-6` and a warning names `claude-opus-9` as priced by
  family fallback

#### Scenario: A dated snapshot of an unlisted id
- **WHEN** the model id is `claude-sonnet-5-9-20261001`
- **THEN** it is priced as `claude-sonnet-5-6` by family fallback
