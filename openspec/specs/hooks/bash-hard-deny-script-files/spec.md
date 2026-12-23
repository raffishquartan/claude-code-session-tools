# hooks/bash-hard-deny-script-files Specification

## Purpose
Defines which script files the `bash-hard-deny` PreToolUse hook reads when a command runs them, how it decides their language, and which deletes in a shell script it refuses.

## Requirements

### Requirement: The file a command runs is read however it is run
The hook SHALL look for deletes and moves into temp or trash locations in every existing file that the command
names literally and runs as a program: by its path, with `source` or `.`, as the script operand of any shell or
interpreter the hook knows, by `uv run`, or redirected into one with `<`; also behind wrappers, in subshells and
substitutions, and through a symlink. A match SHALL be refused with rule `script-file`. Relative paths SHALL be
resolved against the directory the command starts in. Every refusal the raw-word check made before SHALL stand.

#### Scenario: Other spellings
- **WHEN** `bad.sh` holds `rm -rf build` and the command is `./bad.sh`, `source bad.sh`, `/bin/bash bad.sh`, `(bash bad.sh)`, `bash -o pipefail bad.sh`, `bash < bad.sh` or `timeout 5 ./bad.sh`
- **THEN** the command is blocked with rule `script-file`

#### Scenario: Python through uv
- **WHEN** `bad.py` calls `shutil.rmtree('build')` and the command is `uv run bad.py`
- **THEN** the command is blocked with rule `script-file`

#### Scenario: A file only named
- **WHEN** the command is `cat ./bad.sh` or `chmod +x bad.sh`
- **THEN** the command is allowed

### Requirement: The first line decides the language of a file run by its path
A file run by its path SHALL be read as the language of the interpreter its first line names, else of its suffix,
else as a shell script. A file with no interpreter line and a NUL byte in its first line SHALL be treated as a
binary and not read.

#### Scenario: Interpreter line
- **WHEN** `x` starts with `#!/usr/bin/env python3`, calls `os.remove(p)`, and the command is `./x`
- **THEN** the command is blocked with rule `script-file`

### Requirement: Files spelled from the home folder are not read
Outside code texts such as `bash -c '...'`, a file whose path starts with `~` SHALL NOT be read, and the README
SHALL say so.

#### Scenario: Personal script
- **WHEN** `~/x.py` deletes and the command is `python3 ~/x.py`
- **THEN** the command is allowed

### Requirement: Deletes are found anywhere in a shell script
In a shell script file the hook SHALL count a delete in any command position, including after `then`, by the path
of the delete program, after `sudo`, in `find -delete`, `find -exec` and `xargs`, and inside `$(...)`, functions,
`trap` and `bash -c`. A delete found only this way SHALL NOT count when every target starts with a variable other
than `HOME`, `PWD`, `OLDPWD`, a loop variable over literal words, or a variable the script sets once to literal
text. Script text that only names a delete SHALL NOT count here. The older text pattern SHALL still apply, and SHALL be
the only check of a script that does not parse.

#### Scenario: Indented delete
- **WHEN** `x.sh` holds `if true; then rm -rf build; fi` and the command is `bash x.sh` or `./x.sh`
- **THEN** the command is blocked with rule `script-file`

#### Scenario: Own temp file
- **WHEN** the only delete in `x.sh` is `trap 'rm -f "$tmp"' EXIT` with `tmp=$(mktemp)`
- **THEN** the command is allowed

### Requirement: Long shell scripts are refused rather than half read
A shell script over 200,000 characters SHALL be refused with rule `analysis-error` when it names a delete, with
quotes and backslashes ignored, and SHALL otherwise be searched by the text pattern only. Many large files in one
command SHALL NOT take the hook past its timeout.

#### Scenario: Many large scripts
- **WHEN** a command runs twelve shell and twelve Python files just under the size limits, then a script that deletes
- **THEN** the command is blocked, well inside the hook's timeout

### Requirement: A leading directory change is followed when reading scripts
When a line starts with `cd DIR &&`, one or more times, with DIR written literally, the hook SHALL read the
script files the line runs from the directory those commands lead to, as well as where it looks without them.

#### Scenario: Script in the folder changed to
- **WHEN** `tools/bad.py` deletes and the command is `cd tools && python3 bad.py`
- **THEN** the command is refused

#### Scenario: Directory not known
- **WHEN** the command is `cd $DIR && python3 bad.py`
- **THEN** the script is looked for only where it would be without the `cd`
