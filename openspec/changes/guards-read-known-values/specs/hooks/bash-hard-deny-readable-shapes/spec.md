## ADDED Requirements

### Requirement: A file's name is not a delete mention
In a line that is searched for delete mentions, the hook SHALL NOT count a delete verb that begins the name of a file with a common text or
script ending, nor `-delete` inside a word. A verb followed by a separate file name, `-delete` and `--delete` as options, and delete calls in code
SHALL count.

#### Scenario: script named after a delete
- **WHEN** Python from a heredoc reads `hooks/calendar-delete-list.sh`
- **THEN** the command is not refused

#### Scenario: verb and file
- **WHEN** a line with `eval` also holds `rm old.md`
- **THEN** the command is refused

### Requirement: xargs in front of a program that prints is not a delete mention
The hook SHALL NOT count `xargs` as a delete mention when its program is `basename`, `dirname`, `wc`, `stat`, `file`, `readlink` or `realpath`
without a path, after only the options `-0`, `-r`, `-t`, `-n`, `-P` and `-L`.

#### Scenario: names in a loop
- **WHEN** a loop runs over `$(ls -d skills/*/ | xargs -n1 basename)`
- **THEN** the command is not refused

#### Scenario: another option
- **WHEN** a line with `eval` also holds `xargs -I stat stat x`
- **THEN** the command is refused

### Requirement: A document written from a heredoc is not code
`cat > NAME <<E`, where NAME ends in `.md` or `.txt` and nothing is piped, SHALL NOT make a line that also runs code opaque, unless the line
runs a file of that name or a name it cannot read.

#### Scenario: notes and a script
- **WHEN** a line writes `notes.md` from a heredoc that names a delete, then runs `bash check.sh`
- **THEN** the command is not refused

#### Scenario: the document is run
- **WHEN** the line then runs `bash notes.md`, `bash < notes.md` or `bash *.md`
- **THEN** the command is refused

### Requirement: A loop over script names runs only those scripts
For a command word such as `./$h`, where the line sets `h` once in a loop over names or patterns with a script ending, the hook SHALL treat the
command as one of those names and not as any command.

#### Scenario: run each script
- **WHEN** the line is `for h in *.sh; do printf x | ./$h; done`
- **THEN** the command is not refused

#### Scenario: run anything
- **WHEN** the loop is over `*` and the line mentions a delete
- **THEN** the command is refused
