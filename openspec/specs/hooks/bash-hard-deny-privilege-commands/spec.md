# hooks/bash-hard-deny-privilege-commands Specification

## Purpose
Defines how `bash-hard-deny` finds privilege commands (`sudo` and similar) in every parsed command
position, not only by a raw-text pattern.

## Requirements

### Requirement: Privilege commands are refused in every command position
The hook SHALL refuse with rule `sudo` any line in which `sudo`, `sudoedit`, `doas`, `su`, `pkexec`,
`run0`, `please`, `gosu`, `su-exec`, `ksu`, `pfexec`, `runuser`, `setpriv`, `machinectl` or
`systemd-run` is run: as a command word after keywords, assignments and wrappers (including the
wrappers in `hooks/bash-hard-deny-command-positions`), in any letter case or spelling the parser
decodes (quoted, backslash-escaped, ANSI-C, an absolute path), inside `bash -c` and other shell
strings, `eval`, command and process substitutions, subshells and groups, as the command of
`xargs` or `find -exec`, and in any option or environment value the hook scans as a command line.
The trigger SHALL be `privilege:<name>` for that fixed name. A dynamic, glob or brace command word
whose name pattern matches one of the names SHALL be refused with trigger `privilege:dynamic`. An
opaque line whose raw or quote-decoded text names `sudo` or `doas` as a word SHALL be refused with
trigger `mention:sudo` or `mention:doas`, and one naming `with administrator privileges` or
`administratorPrivileges` (macOS `osascript`, AppleScript or JXA) with trigger `mention:admin-privileges`. The raw-text check of earlier releases SHALL stay and
SHALL refuse without a trigger. This rule SHALL keep its position after the delete, script,
heredoc, `gh` and `curl` rules.

#### Scenario: Behind keywords and wrappers
- **WHEN** the command is `for i in 1; do sudo ls; done`, `nohup sudo ls`, `env sudo ls`, `time sudo ls`, `command sudo ls`, `exec sudo ls`, `X=1 sudo ls`, `{ sudo ls; }`, `(sudo ls)` or `uv run sudo ls`
- **THEN** the command is blocked with rule `sudo` and trigger `privilege:sudo`

#### Scenario: Nested and spelled differently
- **WHEN** the command is `bash -c "sudo whoami"`, `echo $(sudo ls)`, `"sudo" ls`, `\sudo ls`, `/usr/bin/sudo ls` or `git -c alias.x='!sudo ls' x`
- **THEN** the command is blocked with rule `sudo`

#### Scenario: Other privilege commands
- **WHEN** the command is `doas ls`, `su root -c ls`, `pkexec ls`, `run0 ls`, `gosu root ls`, `=sudo ls`, `- sudo ls` or `repeat 1 sudo ls`
- **THEN** the command is blocked with rule `sudo`

#### Scenario: Computed command word
- **WHEN** the command is `${X}do ls` or `{su,}do ls`
- **THEN** the command is blocked

#### Scenario: Remote or watched privilege
- **WHEN** the command is `ssh host-alpha sudo ls`, `watch sudo ls` or `watch 's\udo ls'`
- **THEN** the command is blocked with rule `sudo`

#### Scenario: Administrator privileges in AppleScript
- **WHEN** the command is `osascript -e 'do shell script "ls" with administrator privileges'`
- **THEN** the command is blocked with trigger `mention:admin-privileges`

#### Scenario: Text that names sudo
- **WHEN** the command is `grep -n sudo notes.md` or `git commit -m "explain sudo"`
- **THEN** the command is allowed
