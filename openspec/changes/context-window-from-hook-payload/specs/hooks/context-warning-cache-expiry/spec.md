## MODIFIED Requirements

### Requirement: An unknown model uses stated default prices
For a model id missing from the model table, the warning SHALL state that the uncached figure assumes
the default cache-write price for the lifetime in use, alongside the default cache-read price. It
SHALL keep its assumed-window wording when no usable window is reported, and use the reported-window
form (which still states both default prices) when one is.

#### Scenario: Unknown model
- **WHEN** the model id is not in the table, no usable window is reported, the context is 200,000
  tokens and the lifetime is one hour
- **THEN** the message still says the window is assumed
- **AND** it shows `cached till`, says it `assumes the default $10.00/MTok cache-write price`, and shows `~$2.00/turn uncached`

#### Scenario: Unknown model with a reported window
- **WHEN** the model id is not in the table, the hook input reports 1000000, the context is 200,000
  tokens and the lifetime is one hour
- **THEN** the message does not say the window is assumed
- **AND** it shows `cached till`, says it `assumes the default $10.00/MTok cache-write price`, and shows `~$2.00/turn uncached`
