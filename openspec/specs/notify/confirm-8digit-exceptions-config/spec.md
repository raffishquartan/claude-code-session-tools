# notify/confirm-8digit-exceptions-config Specification

## Purpose
TBD - created by archiving change gate-exceptions-config. Update Purpose after archive.

## Requirements

### Requirement: Exceptions come from configuration only
The 8-digit confirmation gate SHALL exempt a gated tool call without a code only when a rule in
the `CCST_CONFIRM_8DIGIT_EXCEPTIONS` environment variable matches it. CCST's source SHALL NOT
hardcode an exception for any specific tool.

#### Scenario: Gated list set, exceptions unset
- **WHEN** `CCST_CONFIRM_8DIGIT_GATED_TOOLS` names a tool and `CCST_CONFIRM_8DIGIT_EXCEPTIONS` is
  unset or empty
- **THEN** every call to that tool goes through the code check, whatever markers exist and
  whoever the message is addressed to

### Requirement: Rule format
The variable SHALL be a JSON array of objects. Each object SHALL have a non-empty string `tool`
and at least one of `marker` (a plain file name of letters, digits, `.`, `_` and `-`, not `.` or
`..`) and `self_send` (the value `true`). It MAY have `field_equals_env` (a non-empty object of
input field to environment variable name) and `field_prefix` (a non-empty object of input field
to non-empty prefix).

#### Scenario: Valid rule list
- **WHEN** the variable is `[{"tool": "mcp__example__a", "marker": "m"}]`
- **THEN** the gate applies that one rule

### Requirement: Rule matching
A rule SHALL match a call when the tool name is equal and every condition it states holds:
`marker` (that file in the markers directory was modified within the last hour), `self_send`
(see its scenario), `field_equals_env` (each field equals its variable, which is set and
non-empty) and `field_prefix` (each field starts with its prefix). The call is exempt when any
rule matches.

#### Scenario: Fresh marker
- **WHEN** a rule is `{"tool": "mcp__example__place_order", "marker": "example_active"}` and the
  marker file is 5 minutes old
- **THEN** a call to `mcp__example__place_order` is allowed without a code

#### Scenario: Expired marker
- **WHEN** the same marker file is 2 hours old
- **THEN** the call goes through the code check

#### Scenario: Field must equal an environment variable
- **WHEN** a rule has `"marker": "m", "field_equals_env": {"recipient": "EXAMPLE_CHAT_ID"}`, the
  marker is fresh, and the call's `recipient` differs from `EXAMPLE_CHAT_ID` or that variable is
  unset
- **THEN** the call goes through the code check

#### Scenario: Field prefix
- **WHEN** a rule has `"marker": "m", "field_prefix": {"subject": "[Report] "}` and the marker is
  fresh
- **THEN** a call whose `subject` starts with `[Report] ` is exempt and one whose subject does
  not is checked

#### Scenario: Self-send
- **WHEN** a rule is `{"tool": "mcp__example__send_mail", "self_send": true}`, `NOTIFY_EMAIL` is
  set, and the call is addressed to and sent from that address with no cc or bcc
- **THEN** the call is exempt; with a cc, a bcc, another recipient, or `NOTIFY_EMAIL` unset it
  is checked

### Requirement: Invalid configuration applies no exceptions
When the variable is set and not valid under the rule format (not JSON, not an array, an entry
that is not an object, an unknown key, a wrong type, an empty object or prefix, or a rule with
neither `marker` nor `self_send`), the gate SHALL apply no exceptions at all and SHALL print the
reason on stderr for each gated call.

#### Scenario: One bad entry disables every rule
- **WHEN** the array holds one valid rule and one entry with an unknown key
- **THEN** a call the valid rule would have exempted goes through the code check, and stderr
  names the problem

#### Scenario: Rule with no condition
- **WHEN** an entry is `{"tool": "mcp__example__send_mail"}`
- **THEN** the configuration is invalid and nothing is exempted

### Requirement: The current rules can be inspected
`ccst doctor` SHALL report the configured exceptions, read from `settings.json` `env` or else
the process environment: OK with a summary of each rule when valid or unset, FAIL with the
validation reason when invalid.

#### Scenario: Invalid value
- **WHEN** `settings.json` `env` sets `CCST_CONFIRM_8DIGIT_EXCEPTIONS` to text that is not JSON
- **THEN** `ccst doctor` reports a FAIL for the exceptions check naming the parse error
