# notify/confirm-8digit-gated-tools-config Specification

## Purpose

Defines where the 8-digit confirmation gate's gated-tool allowlist comes from, so this
personal-policy configuration (which MCP tools count as sensitive enough to require the 8-digit
gate) lives outside CCST's hardcoded, publicly-published source.

## Requirements

### Requirement: The gated-tool list comes from an environment variable, not a hardcoded default
The 8-digit confirmation gate SHALL read its gated-tool allowlist from the
`CCST_CONFIRM_8DIGIT_GATED_TOOLS` environment variable (a comma-separated list of tool names,
whitespace around each name trimmed, empty entries dropped) rather than from a value hardcoded in
CCST's source. When the variable is unset or empty, the gate treats no tool as gated.

#### Scenario: Variable unset
- **WHEN** `CCST_CONFIRM_8DIGIT_GATED_TOOLS` is unset
- **THEN** the gate allows every tool call unconditionally (no tool is treated as gated)

#### Scenario: Variable set with multiple tool names
- **WHEN** `CCST_CONFIRM_8DIGIT_GATED_TOOLS` is set to `"tool-a, tool-b,tool-c"`
- **THEN** the gate treats exactly `tool-a`, `tool-b`, and `tool-c` as gated, with surrounding
  whitespace stripped from each name

#### Scenario: Variable set with an empty entry
- **WHEN** `CCST_CONFIRM_8DIGIT_GATED_TOOLS` is set to `"tool-a,,tool-b"`
- **THEN** the gate treats `tool-a` and `tool-b` as gated and does not treat the empty string as a
  gated tool name

### Requirement: CCST ships no default gated tools
CCST's source SHALL NOT hardcode any specific tool name as gated by default - the concrete list
of which tools require 8-digit confirmation is a deployment's own personal-policy configuration,
supplied externally via `CCST_CONFIRM_8DIGIT_GATED_TOOLS`.

#### Scenario: A fresh install gates nothing until configured
- **WHEN** CCST is freshly installed and `CCST_CONFIRM_8DIGIT_GATED_TOOLS` has never been set
- **THEN** the 8-digit confirmation gate allows every tool call unconditionally, until the
  deploying user sets the environment variable themselves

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
