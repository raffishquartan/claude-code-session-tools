## MODIFIED Requirements

### Requirement: The warning states the cost with a cold cache
The cost clause SHALL give both prices: `~$<warm>/turn cache reads, ~$<cold>/turn uncached`. `<cold>` is the cost of writing the whole current context to the cache at the model's cache-write price for the lifetime in use, which is what the next turn pays once the cache has expired. Both amounts are truncated to two decimal places.

#### Scenario: Sonnet 5.5, one-hour cache
- **WHEN** the context is 500,000 tokens, the model is `claude-sonnet-5-5` and the lifetime is one hour
- **THEN** the clause reads `~$0.05/turn cache reads, ~$2.00/turn uncached`

#### Scenario: Five-minute lifetime uses the five-minute write price
- **WHEN** the context is 500,000 tokens, the model is `claude-sonnet-5-5` and the lifetime is five minutes
- **THEN** the uncached figure is `$1.25`
