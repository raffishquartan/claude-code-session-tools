# hooks/context-window-warning-token-count Specification

## Purpose

Defines which transcript entry the context-window warning measures, so the token count and model
it reports reflect the session's last real API response.

## Requirements

### Requirement: The warning measures the last real assistant response
The context-window warning SHALL take its token count and model id from the last non-sidechain
transcript entry that carries a usage block and whose model is not `<synthetic>`. Entries with
model `<synthetic>` SHALL be ignored regardless of their usage values.

#### Scenario: A synthetic stub after a large real response
- **WHEN** the last real assistant entry reports 180,000 context tokens on `claude-sonnet-5-5` and
  a later `<synthetic>` entry reports zero usage
- **THEN** the warning measures 180,000 tokens, fires, and names Sonnet 5.5

#### Scenario: Only synthetic entries
- **WHEN** every assistant entry with a usage block is `<synthetic>`
- **THEN** the warning treats the session as fresh (zero tokens, no model) and stays silent

### Requirement: A real entry with no model id is measured, not skipped
A non-sidechain entry with a usage block and an empty or missing model (not `<synthetic>`) SHALL
still supply the token count. Its model id SHALL then be the hook input's `model` when that is a
non-empty string, with one trailing `[1m]` in any letter case removed; otherwise the model id SHALL
be treated as unknown for the warning's wording. The hook input's `model` SHALL NOT replace a
non-empty transcript model id.

#### Scenario: Usage without a model
- **WHEN** the last real assistant entry has 180,000 context tokens and no model field, and the hook
  input has neither a `model` nor a usable `context_window`
- **THEN** the warning measures 180,000 tokens and uses the assumed-window wording

#### Scenario: Usage without a model, model in the hook input
- **WHEN** the last real assistant entry has 180,000 context tokens and no model field, and the hook
  input's `model` is `claude-opus-4-6[1m]` or `claude-opus-4-6[1M]`
- **THEN** the warning measures 180,000 tokens and names Opus 4.6 with its cache prices

#### Scenario: The hook input does not override the transcript's model
- **WHEN** the last real assistant entry's model is `claude-sonnet-5-5` and the hook input's `model`
  is `claude-haiku-5-5`
- **THEN** the warning names Sonnet 5.5 with its prices

#### Scenario: A non-string model in the hook input
- **WHEN** the transcript entry has no model, the hook input's `model` is a number or an object, and
  the hook input has no usable `context_window`
- **THEN** the model id is treated as unknown and the assumed-window wording says
  `no model id was recorded`
