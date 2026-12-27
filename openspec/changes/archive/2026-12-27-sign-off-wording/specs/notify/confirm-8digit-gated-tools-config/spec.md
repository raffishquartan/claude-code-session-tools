# Delta: notify/confirm-8digit-gated-tools-config

## ADDED Requirements

### Requirement: Doctor lists the gated tools
`ccst doctor` SHALL report a `confirm-8digit:gated-tools` check that lists the gated tools by name and
says where the list was read from: the `env` block of `~/.claude/settings.json` when the variable is
set there, else the process environment. The check SHALL FAIL when the value in `settings.json` is not
a string, and SHALL say so when no tool is gated.

#### Scenario: Tools configured in settings.json
- **WHEN** the `env` block sets the variable to `"tool-b, tool-a"`
- **THEN** `ccst doctor --all` shows an OK line that lists `tool-a` and `tool-b`, whatever the process
  environment holds

#### Scenario: Nothing configured
- **WHEN** the variable is set in neither place
- **THEN** the line is OK and says that none is configured

#### Scenario: Value of the wrong type
- **WHEN** the `env` block holds a list instead of a string
- **THEN** the check FAILs and says that a comma-separated string is needed
