# cli/names-rewrite Specification

## Purpose
Put `project:` or `repo:` before the bare names in the CCST commands of the user's instruction files, only where the meaning is certain, with a dry run
first, copies and an undo. Everything else is listed for the user to decide.

## Requirements

### Requirement: The dry run shows each change and changes nothing
`ccst names rewrite` SHALL print a diff for each file that would change and make or change no file. A second run after `--write` SHALL find nothing to change.

#### Scenario: Dry run
- **WHEN** a project's `CLAUDE.md` has `` `ccst pdata list --project project-alpha` `` and `ccst names rewrite` runs
- **THEN** stdout has a diff with `--project project:project-alpha`, and the file is as before

### Requirement: Only names in CCST commands change
A change SHALL be the insertion of `project:` or `repo:` directly before a name, and nothing else. The name SHALL follow `--project`, `--to-project` or
`--from-project`, also with `=`, or be the one name of a `ccp` or `ccst orch` command, in a command that starts with `ccst`, `ccmsg`, `ccp` or
`claude-code-usage`, in a code block or between backticks. Exactly one root SHALL have a folder of exactly that name; in a command that takes only projects, a repo
of the same name SHALL not count.

#### Scenario: Other commands and prose
- **WHEN** a file has `gcloud --project project-alpha`, a sentence about `project-alpha`, and a table of records
- **THEN** none of them changes

#### Scenario: A project named like a command
- **WHEN** there is a project `status` and a code block has `ccp status` and `ccp status status`
- **THEN** only the last becomes `ccp status project:status`

#### Scenario: Name with a space
- **WHEN** the command has `--project "my project"` and there is such a project
- **THEN** it becomes `--project "project:my project"`

#### Scenario: Command that takes only projects
- **WHEN** `project-alpha` is a folder of both roots and a code block has `ccst pdata list --project project-alpha`
- **THEN** it becomes `--project project:project-alpha`

### Requirement: What is not certain is listed
Each bare name in a CCST command that is not changed SHALL be listed with file, line and reason: a name in both roots in a command that takes both, one in none, or
spelled otherwise; one that only a repo has in a command that takes projects only; a placeholder or variable; a shortened option; `ccst doctor --repo`; every name
when a configured root cannot be read.

#### Scenario: Name in both roots
- **WHEN** `project-alpha` is a folder of both roots and a file has `ccmsg send --to-project project-alpha --body x` in a code block
- **THEN** the file is not changed and the list names the line and both `project:project-alpha` and `repo:project-alpha`

### Requirement: Text that may not be a command is listed
A command in plain text, a comment, a quoted text, a here-document, a list of words, a code block of another language, or a file that is neither Markdown
nor a shell script SHALL never change, nor one that another program gets as arguments. It SHALL be listed when a folder has the name, and otherwise not,
because it is then most often an example.

#### Scenario: Command in a comment
- **WHEN** a code block has the line `# ccst pdata list --project project-alpha` and there is such a project
- **THEN** the line stays and is listed with the reason

### Requirement: Nothing changes after an unclear place
When the end of a quoted text, a bracket, a backtick or a here-document is not certain, no name after it in that code block SHALL change, nor one in the
command that holds it. Each SHALL be listed as above.

#### Scenario: Mark that is not understood
- **WHEN** a code block has `cat <<$END`, and lines with `ccst pdata list --project project-alpha` follow
- **THEN** none of the lines changes, and each is listed

#### Scenario: Quote that never closes
- **WHEN** a code block has `echo it's`, and the line `ccst pdata list --project project-alpha` follows
- **THEN** the line stays and is listed

#### Scenario: Bracket that never closes
- **WHEN** a code block has `ccst pdata list --project project-alpha $(date`
- **THEN** the line stays and is listed

### Requirement: Size and nesting have limits
A block of over 50,000 characters or over 20 nested quoted substitutions SHALL not be read, nor the rest of its file, nor what follows the last whole block in
the first 200,000 characters of a file. Nothing there SHALL change. The file and the line from which on it is not checked SHALL be named, and the exit
code SHALL be 1.

#### Scenario: Deep nesting
- **WHEN** `ccst names rewrite` reads a file whose code block on line 4 has `"$(` 2,000 times
- **THEN** it says that the file is not checked from line 4 on, and the exit code is 1

#### Scenario: Names before the block
- **WHEN** a file has `` `ccst pdata list --project project-alpha` `` before a block of 60,000 characters
- **THEN** that name is changed, and nothing after it

### Requirement: Which files are read
Without arguments the command SHALL read the `CLAUDE.md` and `CLAUDE.local.md` files of the roots, and of projects and repos to three folders deep,
their `prompts/*.md` and skills, and the user's skills, except those that CCST ships. A folder that it cannot look into SHALL be named and give exit code 1.

#### Scenario: Notes are not searched
- **WHEN** a project has `notes.md` with a bare name in a command and `ccst names rewrite` runs
- **THEN** the file is neither shown nor changed

### Requirement: The user is told what is not read
Other files SHALL be read only when named, each once however often it is named. Without arguments the output SHALL say which files that can hold commands
are not read, and that they can be named.

#### Scenario: One file and a link to it
- **WHEN** `ccst names rewrite --write` gets a file and a link to that file
- **THEN** the file is changed once and the exit code is 0

### Requirement: Records of the past never change
A file below a folder of evidence, correspondence, meeting notes, sessions, dumps or archives SHALL never change, also when it is named or is reached
through a link.

#### Scenario: Evidence
- **WHEN** `ccst names rewrite --write evidence/notes.md` runs for a file in a project
- **THEN** the file is not changed, the reason is printed, and the exit code is 1

### Requirement: The global CLAUDE.md is never edited
For the global `CLAUDE.md`, the files it imports, and copies of them, the command SHALL print file, line, present text and replacement, and SHALL not change
them, also when they are named. A file with a managed block SHALL count as a copy, but not a skill, which can quote the marks of one.

#### Scenario: Line in the global file
- **WHEN** the global `CLAUDE.md` has `` `ccmsg send --to-project project-alpha` `` and `ccst names rewrite --write` runs
- **THEN** stdout has the line and its replacement, and the file is as before

#### Scenario: Skill about a managed block
- **WHEN** a skill quotes `<!-- CCST:messaging START -->` and has a bare name in a command
- **THEN** it is changed as any other skill

### Requirement: Writing is safe
`--write` SHALL first save a copy of each file with its hash, write to the file that a link leads to, and keep line ends, mode and links. A file that
changed since it was read, is gone, is read-only, cannot be read or is not UTF-8 SHALL be left as it is, be named, and give exit code 1; the other files SHALL
be written. It SHALL print the command that undoes the change. It SHALL never commit.

#### Scenario: File saved meanwhile
- **WHEN** the user saves a file after the command has read it
- **THEN** the user's text stays and the output names the file

### Requirement: Undo
`ccst names rewrite --undo <time>` SHALL restore each file of that run that still has the text that was written, leave every other file as it is and name it
with exit code 1. An unknown time SHALL exit 2 and name the times there are. A run whose list is damaged SHALL exit 2, with the place of the copies.

#### Scenario: One file was edited since
- **WHEN** two files were rewritten, one was edited afterwards, and `--undo` runs
- **THEN** the other is restored with its old bytes, the edited one is named, and the exit code is 1

### Requirement: No file changes before every installed version reads the new names
`ccst names rewrite --write` SHALL change no file, exit 1 and say why while records or messages have yet to move to the form of 7.0.0, when no `ccst` is on the PATH,
and while one on the PATH is older than 6.24.0 or does not tell its version. Without `--write` the diff SHALL be shown in each of these cases.

#### Scenario: Records wait
- **WHEN** a store is in the place of 6.x and `ccst names rewrite --write` runs
- **THEN** no file changes, the exit code is 1, and stderr names `ccst upgrade`

#### Scenario: Older installation
- **WHEN** the records moved and the `ccst` on the PATH is 6.14.1
- **THEN** no file changes, and stderr names its path and version
