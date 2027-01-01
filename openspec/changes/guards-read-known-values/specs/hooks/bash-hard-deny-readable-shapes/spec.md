## ADDED Requirements

### Requirement: A file's name is not a delete mention next to a heredoc
In a line that is opaque only because it writes a heredoc and runs code, the hook SHALL NOT count a delete verb that begins the name of a file with a
common text or script ending, nor `-delete` inside a word. A verb followed by a separate file name, `-delete` and `--delete` as options, and
delete calls in code SHALL count. Every other opaque line SHALL be searched as before.

#### Scenario: script named after a delete
- **WHEN** a heredoc that names `hooks/calendar-delete-list.sh` is written and the line then runs `bash check.sh`
- **THEN** the command is not refused

#### Scenario: another kind of opaque line
- **WHEN** a line with `eval` also holds `rm-old.md`
- **THEN** the command is refused

### Requirement: xargs with a program that prints is not a delete mention next to a heredoc
In such a line the hook SHALL NOT count `xargs` when its program is `basename`, `dirname`, `wc`, `stat`, `file`, `readlink` or `realpath`, without a
path, after only the options `-0`, `-r`, `-t`, `-n`, `-P` and `-L`.

#### Scenario: names in a loop
- **WHEN** a line writes a heredoc and loops over `$(ls -d skills/*/ | xargs -n1 basename)` to run a script
- **THEN** the command is not refused

### Requirement: A document written from a heredoc is not code
`cat > NAME.md <<E` with nothing piped SHALL NOT make a line that also runs code opaque, when no other command holds the name or `.md` (commands
that print a file excepted), the line makes no link, and NAME.md is not already a link.

#### Scenario: notes and a script
- **WHEN** a line writes `notes.md` from a heredoc that names a delete, then runs `bash check.sh`
- **THEN** the command is not refused

#### Scenario: the document is named again
- **WHEN** the line then runs `bash notes.md`, `bash check.sh notes.md` or `bash *.md`
- **THEN** the command is refused

### Requirement: A loop over the scripts of a folder is read script by script
When the line is one loop over names or patterns with a script ending and runs `./$NAME`, the hook SHALL look up the matching files in the current
folder and check each like a script named in full. It SHALL refuse the line as before when a name matches nothing, holds a folder, or can change
in the loop.

#### Scenario: harmless scripts
- **WHEN** the line is `for h in *.sh; do printf x | ./$h; done` and no script deletes
- **THEN** the command is not refused

#### Scenario: a script that deletes
- **WHEN** one of the matching scripts holds `rm -rf project-alpha`
- **THEN** the command is refused
