# cli/orch-command Specification

## Purpose
Starts a project's weekly orchestration session with one command (`ccp` or `ccst orch`): picks the
project, checks its orchestration prompt, and launches `ccd` in the project with a first message that
points the session at the prompt and the orchestration skill.

## Requirements

### Requirement: `ccp` and `ccst orch` start a project orchestration session
`ccp` (an installed command) and `ccst orch` SHALL accept the same arguments and share one code path.
`ccp [start] [project:NAME]` SHALL change into the project's directory and launch `ccd` there with the tag
`<project>-orchestration` and a first message naming `prompts/orchestration.md` and the
`pm-do-project-weekly-orchestration` skill. In a project that says nowhere how it is orchestrated the message SHALL name the skill's
`references/first-orchestration.md` too, and while a draft exists it SHALL name the draft (see `cli/first-orchestration`). The launch SHALL use an argument list, never a shell. The
message SHALL contain no file content and no user text.

#### Scenario: Start with a valid project
- **WHEN** `ccp project:project-alpha` runs in a terminal, `project-alpha` is under the strict root and has a valid prompt file
- **THEN** `ccd` is launched with the working directory set to that project, tag
  `project-alpha-orchestration` and one message argument naming `prompts/orchestration.md` and the skill

#### Scenario: Same arguments through ccst
- **WHEN** `ccst orch project:project-alpha` runs in the same situation
- **THEN** the launch is identical to `ccp project:project-alpha`, and the install auto-sync check ran first with noun `orch`

#### Scenario: Reserved word as a project name
- **WHEN** a project is named `status` and the user runs `ccp project:status`
- **THEN** that project is started, while `ccp status` shows the status table

#### Scenario: Version and help
- **WHEN** `ccp --version` or `ccp --help` runs
- **THEN** it prints and exits 0 (so `ccst doctor` can check the command)

### Requirement: A real start needs a terminal
A start that would launch `claude` SHALL exit 1 with a message that an interactive session needs a
terminal when stdin or stdout is not a terminal. `--dry-run` SHALL be exempt.

#### Scenario: Started from a pipe
- **WHEN** `ccp project:project-alpha` runs with stdout redirected
- **THEN** nothing is launched, the exit code is 1 and the message says a terminal is needed

### Requirement: Projects are chosen from the list of plain project directories
The candidates SHALL be the direct child directories of the strict root whose names match
`^[a-z0-9]+(-[a-z0-9]+)*$` and whose resolved path is a direct child of the root with the same name. A project argument SHALL select the candidate with
exactly that name. Part of a name SHALL select nothing. No argument text SHALL be joined into a path. Anything else SHALL be reported as not a project.

#### Scenario: Injection attempts
- **WHEN** the argument is `x; touch f`, `$(id)`, `../project-bravo`, `project-alpha//` or an absolute path outside the roots
- **THEN** it is refused with exit 2, and no directory is changed and no process started

#### Scenario: Symlink out of the root
- **WHEN** `project-alpha` under the root is a symlink to a directory elsewhere
- **THEN** it is not listed, and naming it reports that it resolves outside the projects root

#### Scenario: Symlink to another project
- **WHEN** `project-alpha` is a symlink to `project-bravo` in the same root
- **THEN** it is not listed, and naming it reports that it resolves to project-bravo

#### Scenario: Unique prefix as argument
- **WHEN** `ccp project:project-a` runs and only `project-alpha` starts with `project-a`
- **THEN** it is reported as not a project, `project-alpha` is not started, and the chooser is offered on a terminal

#### Scenario: Ambiguous prefix as argument
- **WHEN** `ccp project:project-` runs and two projects start with it
- **THEN** it is reported as not a project, as any other name that none has

### Requirement: Unknown or missing project shows a list to pick from
With no project, or an unknown one, the command SHALL print a numbered list of the candidates, after a
complaint (and close names) when a name was given. When stdin and stderr are terminals the user picks by
number or by a name as listed; blank, `q` or end of input cancels with exit 0; Ctrl-C exits 130
without a traceback; three unrecognised answers exit 2. Otherwise the command SHALL print the list on
stderr, not read stdin, and exit 2.

#### Scenario: No argument on a terminal
- **WHEN** `ccp` runs on a terminal with projects `project-alpha` and `project-bravo` and the user types `2`
- **THEN** `project-bravo` is started

#### Scenario: Bad name on a terminal
- **WHEN** `ccp project:project-alpa` runs on a terminal
- **THEN** the output says `project:project-alpa` is not a project, suggests `project:project-alpha`, and lists the projects

#### Scenario: More than ten projects
- **WHEN** the root has twelve valid projects
- **THEN** all twelve are listed and each can be picked

#### Scenario: Invalid input at the chooser
- **WHEN** the user types an unrecognised answer three times
- **THEN** the command exits 2

#### Scenario: Ctrl-C
- **WHEN** the user presses Ctrl-C at the chooser
- **THEN** the exit code is 130, nothing is created and no traceback is printed

#### Scenario: No valid project
- **WHEN** the root has no valid project
- **THEN** the command says so, names the root and exits 1

#### Scenario: No terminal
- **WHEN** `ccp` runs with stdin not a terminal and no argument
- **THEN** the list is printed on stderr, nothing is read from stdin and the exit code is 2

#### Scenario: Stderr redirected
- **WHEN** stdin is a terminal but stderr is not
- **THEN** the chooser is not offered; the list is printed on stderr and the exit code is 2

#### Scenario: Roots not configured
- **WHEN** the strict root variable is unset
- **THEN** the standard roots error is printed and the exit code is 1

### Requirement: The prompt file is checked before launch
The prompt file is `<project>/prompts/orchestration.md`. Start SHALL refuse, with a message naming the
fix and exit 1, when it is there but is not a regular file after following symlinks, cannot be opened,
is empty or whitespace only, or is larger than 65536 bytes (the most one read of the session's Read
tool holds). A symlink to a readable regular file SHALL be accepted. A missing file SHALL be no error, other than beside an older profile.

#### Scenario: Oversized prompt
- **WHEN** the prompt file is 65537 bytes
- **THEN** start exits 1 stating its size and the limit, and nothing is launched

#### Scenario: Exactly at the limit
- **WHEN** the prompt file is 65536 bytes of text
- **THEN** the check passes

#### Scenario: Shared prompt by symlink
- **WHEN** `prompts/orchestration.md` is a symlink to a readable file outside the project
- **THEN** the check passes

#### Scenario: Unreadable prompt
- **WHEN** the file's mode forbids reading by the user
- **THEN** start exits 1 naming the path and suggesting `chmod`

#### Scenario: Empty prompt
- **WHEN** the file is empty
- **THEN** start exits 1 suggesting editing it or `ccp init --force`

#### Scenario: Not a regular file
- **WHEN** the path is a directory or a broken symlink
- **THEN** start exits 1 saying it is not a regular file

### Requirement: An existing profile elsewhere is never shadowed
Before a start without a prompt file, `init` and `init --force` the command SHALL look
for `orchestration-profile.md` in the project root and for an `orchestration profile:` line in the
project's `CLAUDE.md` that names an existing file other than `prompts/orchestration.md`. When one exists the
command SHALL create nothing, exit 1, name where the profile is and tell the user to move it to
`prompts/orchestration.md`. It SHALL NOT copy it.

#### Scenario: Older profile file
- **WHEN** `project-alpha/orchestration-profile.md` exists, there is no prompt file, and `ccp project:project-alpha` or `ccp init project:project-alpha` runs
- **THEN** nothing is created, the exit code is 1 and the message names `orchestration-profile.md` and the move

#### Scenario: Profile named in CLAUDE.md
- **WHEN** the project's `CLAUDE.md` has the line `orchestration profile: docs/profile.md`
- **THEN** the same refusal names the CLAUDE.md line

#### Scenario: Line names no existing file
- **WHEN** the `CLAUDE.md` line is prose (`orchestration profile: none yet`) or names a file that does not exist
- **THEN** it is not a profile and `init` and start proceed

#### Scenario: CLAUDE.md names the prompt file itself
- **WHEN** the line names `prompts/orchestration.md`
- **THEN** it is not treated as another location

### Requirement: `init` writes the default prompt and never overwrites an edit
`ccp init project:NAME` SHALL write `prompts/orchestration.md` from the skill's `references/default-prompt.md`
with `<project>` replaced, using exclusive creation. An existing file SHALL be left untouched with exit 0.
`--force` SHALL first save the old file beside it as `orchestration.md.<yyyy.MM.dd-HHmm>.bak`, never
overwriting an earlier backup. A symlinked `prompts` or target, a target that is not a regular file, and a failed write SHALL each be refused with a message and exit 1. The new file and the `.bak` SHALL keep the old file's mode. Without a project, or
with an unknown one (exact name only), it SHALL exit 2 and offer no chooser.

#### Scenario: First run
- **WHEN** `ccp init project:project-alpha` runs and the project has no prompt
- **THEN** the file exists with the project's name in it and the exit code is 0

#### Scenario: Re-run over an edited file
- **WHEN** the file has been edited and `ccp init project:project-alpha` runs again
- **THEN** the file is unchanged byte for byte and the output says it exists and was left as is

#### Scenario: Re-run over the default
- **WHEN** the file equals the default and `init` runs again
- **THEN** the output says unchanged and the exit code is 0

#### Scenario: Force
- **WHEN** `ccp init project:project-alpha --force` runs over an edited file
- **THEN** the file holds the default, and a `.bak` file beside it holds the edited text

#### Scenario: Force twice in a minute
- **WHEN** `--force` runs twice within one minute
- **THEN** both backups exist under different names

#### Scenario: Target is a directory
- **WHEN** `prompts/orchestration.md` is a directory and `--force` is given
- **THEN** init exits 1 saying it is not a regular file, with no traceback

#### Scenario: Unwritable project
- **WHEN** the project folder cannot be written
- **THEN** the command exits 1 with a message that contains `cannot write` and creates nothing

#### Scenario: Failed replace
- **WHEN** the final replace fails
- **THEN** the old file is unchanged and no temporary file remains

#### Scenario: Permissions kept
- **WHEN** `--force` replaces a file with mode 0600
- **THEN** the new file and the `.bak` are 0600

#### Scenario: Symlinked prompts folder
- **WHEN** `prompts` is a symlink to a directory
- **THEN** init exits 1 and writes nothing

#### Scenario: Symlinked target
- **WHEN** the target is a symlink and `--force` is given
- **THEN** init exits 1 and nothing is written through the link

#### Scenario: Text with braces
- **WHEN** the project name is substituted into the default
- **THEN** braces and percent signs elsewhere in the default are unchanged

#### Scenario: No project or unknown project
- **WHEN** `ccp init` runs with no project, or `ccp init project:project-zzz` for a project that does not exist
- **THEN** a usage error is printed (with the list for an unknown name) and the exit code is 2, with or without a terminal

### Requirement: Tag rule checked up front, same-day collision gets a numbered tag
The command SHALL check the tag `<project>-orchestration` with `rules.check_session_init` before any
directory change or prompt, exiting 1 on failure. When `cc-sessions/<yyyyMMdd>-<tag>` exists and its
session has user messages (the helper `ccd` uses), the tag SHALL become `<project>-orchestration-2`,
`-3` and so on up to 20, then exit 1. A folder with no user messages SHALL be reused. The date SHALL be
the one passed to `ccd`.

#### Scenario: Second session the same day
- **WHEN** a non-empty session folder for today's `project-alpha-orchestration` exists
- **THEN** the launch uses `project-alpha-orchestration-2` and the output names `ccr` for resuming the first

#### Scenario: Empty leftover
- **WHEN** today's folder exists but its session has no user messages
- **THEN** the unsuffixed tag is used

#### Scenario: No free tag
- **WHEN** twenty tags for today are taken
- **THEN** the command exits 1

#### Scenario: Tag refused by ccd's rule
- **WHEN** `rules.check_session_init` rejects the tag
- **THEN** the command exits 1 with its message before changing directory

### Requirement: Launch preconditions
The command SHALL exit 1 with the fix when `claude` is not on `PATH`, in a real start and a dry run
alike, before changing directory, and SHALL pass any `ccd` validation failure through with exit 1.

#### Scenario: No claude
- **WHEN** `claude` is not on `PATH` and the project and prompt are valid
- **THEN** the command exits 1 saying so

### Requirement: Dry run runs every check of a real start
`ccp --dry-run [project:NAME]` SHALL run the same checks in the same order as a real start (project, tag rule and
collision, prompt, existing profile, `claude` on `PATH`), except the terminal requirement, and on success SHALL print the
project, prompt state, tag, session folder, launch command and message, creating and launching nothing.

#### Scenario: Dry run succeeds
- **WHEN** everything is valid and `ccp --dry-run project:project-alpha` runs, even with stdout redirected
- **THEN** the report is printed and nothing is created or launched

#### Scenario: Dry run fails where a launch would
- **WHEN** the prompt file is empty
- **THEN** the dry run exits 1 with the same message as a real start

#### Scenario: Dry run of a first orchestration
- **WHEN** the project has no prompt
- **THEN** the report shows the prompt as missing and the first-orchestration message, and nothing is created

### Requirement: `status` reports every project
`ccp status` and `ccst orch status` SHALL print the strict root, then for each candidate project its name,
prompt state (`present`, `default, not filled in`, `missing` or `invalid: <reason>`, using the start checks, with the location of
an older profile when one exists, and whether a draft waits for review) and the newest `cc-sessions/yyyyMMdd-*` folder whose name contains
`orchestrat`, or `-`. A folder named by `CLD_SESSION_DIR` and any folder whose session is known to have no user
messages SHALL NOT count; a folder whose transcript cannot be found SHALL count; same-day numbered folders sort by number. It SHALL start and change no session
and SHALL exit 2 on extra arguments. With a project name it SHALL print that project's waiting messages and last run instead. Without one
it SHALL name each unattended run under way.

#### Scenario: Run under way
- **WHEN** an unattended run of `project-alpha` is under way and `ccp status` runs
- **THEN** a line names its session, its project and `ccp stop project:project-alpha`

#### Scenario: Mixed projects
- **WHEN** `project-alpha` has a prompt and a used orchestration session folder and `project-bravo` has neither
- **THEN** the table shows `present` and the folder name for `project-alpha`, and `missing` and `-` for `project-bravo`

#### Scenario: Transcript gone
- **WHEN** an orchestration folder's transcript can no longer be found
- **THEN** the folder still counts, because it is not known to be empty

#### Scenario: Numbered folders
- **WHEN** `...-orchestration-9` and `...-orchestration-10` exist for the same day
- **THEN** `-10` is shown

#### Scenario: Just-created scaffold
- **WHEN** the newest orchestration folder holds a session with no user messages
- **THEN** the table shows the next older used folder, or `-`

#### Scenario: Own session
- **WHEN** `CLD_SESSION_DIR` names the newest orchestration folder
- **THEN** that folder is skipped

#### Scenario: Extra argument
- **WHEN** `ccp status project:project-alpha project:project-bravo` runs
- **THEN** a usage error is printed and the exit code is 2

#### Scenario: One project
- **WHEN** `ccp status project:project-alpha` runs
- **THEN** that project's waiting messages and last run are printed, not the table

### Requirement: `ccp` is a checked, documented command
`ccst doctor` SHALL check that `ccp` is on `PATH` like the other installed commands. The README SHALL
name `ccp` in its install line, its "Other commands" line and its command reference, and
`docs/orchestration-command.md` SHALL give the setup steps each with a check, and an error-to-fix table
with a row for every error fragment `lib/orch.py` defines.

#### Scenario: Doctor
- **WHEN** `ccst doctor` runs and `ccp` is not on `PATH`
- **THEN** the `PATH:ccp` check FAILs

#### Scenario: Guide present
- **WHEN** `tests/test_orch_docs.py` runs
- **THEN** it finds `ccp` in both README command lines, an `orch` row in the command reference, and every
  error fragment of `lib/orch.py` in the guide's table

### Requirement: A project can be given by its qualified name
Every `ccp` and `ccst orch` command with a project argument SHALL accept `project:<name>`, also as the answer to the list. `repo:<name>` SHALL be refused with
the statement that `ccp` takes repos in a later release.

#### Scenario: Qualified name
- **WHEN** `ccp project:project-alpha` runs
- **THEN** the project `project-alpha` is started

#### Scenario: Qualified prefix
- **WHEN** `ccp project:project-a` runs and only `project-alpha` exists
- **THEN** it is reported as not a project

#### Scenario: Name without its kind
- **WHEN** `ccp project-alpha` runs on a terminal
- **THEN** the exit code is 2, the message holds `ccp project:project-alpha`, and no list is offered

#### Scenario: Repo
- **WHEN** `ccp run repo:project-bravo` runs
- **THEN** nothing starts, the exit code is 2 and the message says that repos come in a later release
