# hooks/bash-hard-deny-denial-reasons Specification

## Purpose
Defines how a `bash-hard-deny` refusal names the rule and the kind of trigger that caused it, so
the agent and later reviews can tell refusals apart without reading prose.

## Requirements

### Requirement: Every refusal names its rule
Every refusal message SHALL end with a line `bash-hard-deny rule: <rule>`, followed by
` (<trigger>, ...)` when the refusal has trigger identifiers. `<rule>` SHALL be one of the verdict
names in `hooks/bash-hard-deny-denial-log`. The rest of each message SHALL stay as it is.

#### Scenario: sudo refusal
- **WHEN** the hook blocks `sudo ls`
- **THEN** the message ends with `bash-hard-deny rule: sudo`

#### Scenario: Opaque-command refusal
- **WHEN** the hook blocks `ssh host-alpha 'rm -rf x'`
- **THEN** the message ends with `bash-hard-deny rule: delete-opaque (opaque-runner:ssh, mention:rm)`

### Requirement: Delete refusals name the kind of trigger
A `delete-outside-allowed` refusal SHALL carry one trigger identifier: `target-outside-allowed`,
`no-session-scratchpad`, `link-or-move-in-command`, `opaque-command`, or the first reason the
targets cannot be known: `dynamic-command-word`, `xargs-targets`, `rmdir-parents`,
`find-files0-from`, `find-follows-symlinks`, `no-literal-targets`.

#### Scenario: Targets from xargs
- **WHEN** the hook blocks `ls | xargs rm`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `xargs-targets`

#### Scenario: Plain delete
- **WHEN** the hook blocks `rm -rf build`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `target-outside-allowed`

### Requirement: Script, heredoc and analysis refusals name what was found
A `script-file` or `heredoc` refusal SHALL carry the kind of content found: `delete`,
`delete-by-move`, `move-call`, `gh-delete` or `curl-delete`. An `analysis-error` refusal SHALL
carry `exception:<type name>`, the Python exception class name only.

#### Scenario: Heredoc delete
- **WHEN** the hook blocks a `python3 <<'EOF'` heredoc whose body calls `os.remove("/home/alice/x")`
- **THEN** the rule is `heredoc` and the trigger is `delete`

### Requirement: Trigger identifiers contain no command text
Trigger identifiers SHALL come only from the hook's fixed lists. They SHALL NOT contain arguments,
paths, variable names or any other text copied from the command. The message prose before the rule
line may still quote the command as it does today.

#### Scenario: Variable as a command
- **WHEN** the hook blocks `$SECRET_TOKEN_VALUE_123 -rf x`
- **THEN** the trigger is `dynamic-command-word` and no trigger identifier contains `SECRET`

#### Scenario: Glob command word
- **WHEN** the hook blocks `/opt/x/bin/r* -rf /home/alice/project-alpha`
- **THEN** the trigger is `dynamic-command-word` and contains no part of the path
