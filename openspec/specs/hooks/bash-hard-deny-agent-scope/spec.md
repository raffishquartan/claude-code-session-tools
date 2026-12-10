# hooks/bash-hard-deny-agent-scope Specification

## Purpose
Defines what the `bash-hard-deny` delete checks apply to: commands the agent executes, not text that only names a delete, with `/tmp` as a second scratch area and a block message that says so.

## Requirements

### Requirement: Deletes strictly inside /tmp are allowed
The hook SHALL allow a delete command whose every target resolves strictly inside `realpath(/tmp)`, under the same literal-path, no-`..`, no-symlink-escape and no-link-or-move-in-the-same-command rules as the session scratchpad. `/tmp` itself SHALL NOT be deletable.

#### Scenario: Nested directory in /tmp
- **WHEN** the command is `rm -rf /tmp/work/sub`
- **THEN** the command is allowed

#### Scenario: Symlink out of /tmp
- **WHEN** `/tmp/link` points outside `/tmp` and the command is `rm /tmp/link/keep.txt`
- **THEN** the command is blocked

#### Scenario: Session working directory
- **WHEN** the command is `rm cc-sessions/tag/working/draft.md` from a project outside `/tmp`
- **THEN** the command is blocked

### Requirement: Text that names a delete does not block
A heredoc SHALL be treated as fed to an interpreter only when the interpreter word is in command position. For `python*` script files and heredocs, the hook SHALL parse the code and block only on a call to a delete function or a shell-out call whose command starts with a delete verb; a docstring, comment or string that names one SHALL NOT block. Code that does not parse, or that builds code at run time, SHALL be scanned as text.

#### Scenario: ccmsg subject mentions python
- **WHEN** the command is `ccmsg send --subject 'fix python rm'` with a heredoc body naming `os.remove(path)`
- **THEN** the command is allowed

#### Scenario: Python script naming a delete in a docstring
- **WHEN** a `python3` script file contains only a docstring mentioning `os.remove(path)`
- **THEN** the command is allowed

#### Scenario: Python script shelling out to rm
- **WHEN** a `python3` script file calls `subprocess.run(["rm", "-rf", "x"])`
- **THEN** the command is blocked

#### Scenario: Dynamic code
- **WHEN** a `python3` script file calls `exec` on a string that deletes a path
- **THEN** the command is blocked

### Requirement: The block message states its scope
Every deletion block message SHALL say the hook constrains what the agent runs and that product code can still be written with Edit or Write, name the `/tmp` and scratchpad exception, say that `working/` and `out/` stay blocked, and tell the agent to present a deletion list with a paste-ready command.

#### Scenario: Message content
- **WHEN** `rm /home/alice/x` is blocked
- **THEN** the message contains "what the agent runs", "Edit or Write", "paste-ready" and "/tmp"
