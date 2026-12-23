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
- **THEN** the message ends with `bash-hard-deny rule: sudo (privilege:sudo)`

#### Scenario: Opaque-command refusal
- **WHEN** the hook blocks `ssh host-alpha 'rm -rf x'`
- **THEN** the message ends with `bash-hard-deny rule: delete-opaque (opaque-runner:ssh, mention:rm)`

### Requirement: Delete refusals name the kind of trigger
A `delete-outside-allowed` refusal SHALL carry one trigger identifier: `target-outside-allowed`,
`no-session-scratchpad`, `link-or-move-in-command`, `opaque-command`, or the first reason the
targets cannot be known: `dynamic-command-word`, `xargs-targets`, `rmdir-parents`,
`find-files0-from`, `find-follows-symlinks`, `no-literal-targets`, `delete-option:tar`,
`delete-option:rsync`, `delete-option:git-clean`, `delete-option:rclone`, `delete-option:diskutil`,
`delete-option:zip`, `delete-option:7z`, `delete-option:trash-empty`.

#### Scenario: Targets from xargs
- **WHEN** the hook blocks `ls | xargs rm`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `xargs-targets`

#### Scenario: Plain delete
- **WHEN** the hook blocks `rm -rf build`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `target-outside-allowed`

#### Scenario: Delete option
- **WHEN** the hook blocks `git clean -fdx`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `delete-option:git-clean`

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

### Requirement: Unreadable-code and privilege refusals name their trigger
An `unreadable-code` refusal SHALL carry exactly one trigger identifier: `line-built-code`,
`stdin-code`, `xargs-code`, `unreadable-script-write`, `glob-qualifier-code`,
`expansion-runs-code`, `command-table`, or `decoder:<id>`, where `<id>` is one of `base64`,
`base32`, `basenc`, `b64decode`, `b32decode`, `b16decode`, `a85decode`, `b85decode`,
`decodebytes`, `atob`, `xxd`, `uudecode`, `openssl`, `unhexlify`, `fromhex`, `fromcharcode`,
`rot13`, `gunzip`, `zcat`, `bunzip2`, `unxz`, `unzstd`, `gzip`, `bzip2`, `xz`, `zstd`,
`decompress`, `buffer-from`. A privilege refusal found in parsed words or by a mention SHALL carry
`privilege:<name>` for the listed command, `privilege:dynamic`, `mention:sudo`, `mention:doas` or
`mention:admin-privileges`; one found only by the raw-text check carries none. When several rules
apply to one line, the first in the hook's order wins: `unreadable-code`, the delete rules, the
script and heredoc rules, `gh`, `curl`, the privilege rule, then the rest.

#### Scenario: Decoder trigger
- **WHEN** the hook blocks `ssh host-alpha 'echo cm0gLXJmIH4K | base64 -d | sh'`
- **THEN** the rule is `unreadable-code` and the trigger is `decoder:base64`

#### Scenario: Which rule wins
- **WHEN** the hook blocks `echo cm0gLXJmIH4K | base64 -d | doas sh`
- **THEN** the rule is `unreadable-code`

#### Scenario: Privilege behind a wrapper
- **WHEN** the hook blocks `nohup doas ls`
- **THEN** the rule is `sudo` and the trigger is `privilege:doas`
