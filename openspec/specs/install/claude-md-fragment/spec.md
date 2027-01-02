# install/claude-md-fragment Specification

## Purpose

Defines the content contract of the sentinel-delimited CCST block that `ccst install-everything
--apply` (via `claude_md_install.py`) merges into a user's `~/.claude/CLAUDE.md`, so installed
sessions are told about CCST-provided capabilities rather than defaulting to ephemeral-only
behavior.

## Requirements

### Requirement: The fragment documents cross-session task tracking
The CCST-managed CLAUDE.md block SHALL include a section documenting Claude Code's
`TaskCreate`/`TaskList`/`TaskGet`/`TaskUpdate` tools as genuine cross-session persistent task
tracking, in the same style as the existing "Inter-session messaging" section (what the tools are,
how to discover them via `ToolSearch`, and that they should be used instead of telling the user
task tracking beyond the current session isn't possible).

#### Scenario: Fragment installed via `ccst install-everything --apply`
- **WHEN** the CCST block is written or updated in `~/.claude/CLAUDE.md`
- **THEN** it contains a section on `TaskCreate`/`TaskList`/`TaskGet`/`TaskUpdate` alongside the
  existing "Inter-session messaging" section, within the same sentinel-delimited managed block

#### Scenario: Fragment states the actual persistence scope
- **WHEN** the task-tracking section describes how far a task persists
- **THEN** it states that persistence is scoped by `CLAUDE_CODE_TASK_LIST_ID` - which `ccd`/`ccr`
  set from the project directory's name (`lib/tasklist.py`, which adds its kind) - so sessions in the same
  project share a task list and sessions in different projects do not, rather than describing
  persistence as either purely per-session or unconditionally global

### Requirement: The fragment is organized as independently-installable sections
The CCST-managed content in `~/.claude/CLAUDE.md` SHALL be organized as a registry of named
sections, each delimited by its own `<!-- CCST:<section-id> START -->` / `<!-- CCST:<section-id>
END -->` sentinel pair, so any subset can be installed or removed without affecting the others.
Uninstalling with no section selected SHALL process every registered section. Installing with no section
selected SHALL process every registered section except an optional one that the file does not have.

#### Scenario: Installing a single section leaves the others untouched
- **WHEN** `ccst claude-md install --section workflow --apply` runs against a CLAUDE.md that
  already has the `messaging` section installed
- **THEN** the `workflow` section is added and the existing `messaging` section's content is
  byte-for-byte unchanged

#### Scenario: Omitting --section processes every registered section
- **WHEN** `ccst claude-md install --apply` runs with no `--section` given
- **THEN** every section that is not optional (`messaging`, `workflow`, `agents`, `confirm-gate`,
  `date-format`) is installed or updated in one pass

#### Scenario: An optional section that is installed
- **WHEN** `ccst claude-md install --apply` runs with no `--section` and the file has an out-of-date `reply-format` section
- **THEN** that section is updated too

#### Scenario: Uninstalling one section leaves the others in place
- **WHEN** `ccst claude-md uninstall --section agents --apply` runs against a CLAUDE.md with
  multiple sections installed
- **THEN** only the `agents` section's sentinel-delimited block is removed; every other installed
  section remains

#### Scenario: An unknown section id is rejected before any write
- **WHEN** `ccst claude-md install --section not-a-real-section` is given
- **THEN** the command reports an error naming the valid section ids and does not modify the file

#### Scenario: A malformed section's markers don't block an unrelated section
- **WHEN** the `agents` section's sentinel markers in CLAUDE.md are malformed (unbalanced or out
  of order) and `ccst claude-md install --section workflow --apply` is run
- **THEN** the `workflow` section installs successfully; the malformed `agents` markers only
  raise an error when `agents` itself is one of the requested sections

### Requirement: The fragment documents session working-file conventions
The CCST-managed CLAUDE.md content SHALL include a `workflow` section documenting that sessions
started via `ccd`/`ccr` get a `working/` and `out/` directory, that a deliverable likely to go
through multiple rounds of iteration should be drafted as a file under `working/` and the
confirmed final version moved to `out/`, that every `ccd`/`ccr` session, including trivial ones,
MUST have a `working/WORKLOG.md` created as the first action of the session and appended to
incrementally with one entry per meaningful step or decision, each headed with
`yyyy-MM-dd HH:mm` (not only when a compact is attempted or when asked), that the `worklog-guard`
hook blocks a manual `/compact` when that file is stale, and that the user may be editing the same
file concurrently (re-read before further edits; never discard a change the user made directly
without being asked).

#### Scenario: `workflow` section installed
- **WHEN** the `workflow` section is written or updated in `~/.claude/CLAUDE.md`
- **THEN** it documents the `working/`→`out/` draft-then-finalize convention, the mandatory
  `working/WORKLOG.md` (first action, incremental, timestamped entries) and its `worklog-guard`
  relationship, and the concurrent-editing caution, within its own
  `<!-- CCST:workflow START/END -->` sentinel pair

#### Scenario: WORKLOG paragraph wording
- **WHEN** the `workflow` section is rendered
- **THEN** its WORKLOG paragraph reads exactly: "Every `ccd`/`ccr` session, including trivial
  ones, MUST have a `working/WORKLOG.md`. Create it as the first action of the session, before
  any other work, and append to it incrementally as the session progresses - not only when a
  compact is attempted or when asked. Add one entry per meaningful step or decision, each headed
  with `yyyy-MM-dd HH:mm`. The `worklog-guard` hook blocks a manual `/compact` when the file is
  stale."

### Requirement: The fragment documents agent working-folder conventions
The CCST-managed CLAUDE.md content SHALL include an `agents` section documenting the
`<session-dir>/agents/<session-tag>--<task-slug>/` working-folder convention for dispatched
subagents (a `prompt.md` written before dispatch, an append-only `WORKLOG.md`, deliverables
written into the folder rather than returned inline), the `<session-tag>: ` prompt-prefix
convention, and pointers to the `select-agent-model` and `do-executor-critic-assessor-loop`
skills. It SHALL ask for `select-agent-model` to be loaded before a session's first Agent call that sets
a model, not before every call, and SHALL name the skill as the source of truth for the choice. It SHALL NOT claim that any hook enforces the prompt-prefix convention, since none does.

#### Scenario: `agents` section installed
- **WHEN** the `agents` section is written or updated in `~/.claude/CLAUDE.md`
- **THEN** it documents the agent working-folder layout, the `prompt.md`/`WORKLOG.md`/deliverables
  contents, the `<session-tag>: ` prefix, and points to `select-agent-model` and
  `do-executor-critic-assessor-loop` rather than duplicating their guidance, within its own
  `<!-- CCST:agents START/END -->` sentinel pair

#### Scenario: No session context to anchor the convention to
- **WHEN** a session has no active session tag or session directory (not a `ccd`/`ccr` session)
- **THEN** the `agents` section's guidance states that the folder convention is skipped in that
  case, rather than presenting it as unconditional

### Requirement: The fragment documents the 8-digit confirmation gate
The CCST-managed CLAUDE.md content SHALL include a `confirm-gate` section stating the two ways to
act on something that needs sign-off:
- An 8-digit code, when the `confirm-8digit` hook blocks the call and asks for one, when an
  instruction asks for a code, or when the action cannot be undone and a check cannot settle whether it is right.
- Otherwise, checking that the action is safe and correct, doing it, and reporting what was checked,
  without stopping to ask for a go-ahead.

The section SHALL state that a failed or impossible check needs a code, and that a step the user has
reserved stays reserved. For a code it SHALL state that the code comes from the
`generate-8digit-code` skill, that the hook's printed `APPROVE` line is shown unchanged in the same
message, that only the user's own typed reply counts as confirmation, and that a blocked call is
never done any other way. It SHALL state that no code is generated when the hook says that none
unlocks the call and that the steps the hook prints are followed instead, giving those for a direct
`terraform apply`. It SHALL state that the blocked calls are set per installation, and name the
command that shows them and the lines to read in its output.

#### Scenario: `confirm-gate` section installed
- **WHEN** the `confirm-gate` section is written or updated in `~/.claude/CLAUDE.md`
- **THEN** it states both ways to sign off, the rules for a code and where to see which calls are
  blocked, within its own `<!-- CCST:confirm-gate START/END -->` sentinel pair

#### Scenario: An action that a check can settle
- **WHEN** an action is not blocked, no instruction asks for a code or reserves it, and a check shows
  that it is safe and correct
- **THEN** the section tells the session to do it and report the check, not to ask for a go-ahead

#### Scenario: A check that fails
- **WHEN** the check fails or cannot be done
- **THEN** the section tells the session to use a code

#### Scenario: A call that no code unlocks
- **WHEN** the hook refuses a direct `terraform apply` and says that no code unlocks it
- **THEN** the section tells the session not to generate a code, and to save a plan, run
  `ccst tf review` on it and run the `ccst tf apply` line that prints, which asks for a code

### Requirement: The fragment documents the date format convention
The CCST-managed CLAUDE.md content SHALL include a `date-format` section stating the date
convention that applies to everything a session writes:
- Filenames and folder names use `yyyy.MM.dd` for the date part, `yyyy.MM.dd-HHmm` with a time and
  `yyyy.MM` for a partial date.
- A formal external letter uses the long form (for example "5 October 2026") in its header only.
- Everything else uses `yyyy-MM-dd`: prose, logs, CSV/TSV and pdata date fields, frontmatter,
  JSON/YAML, commit text and chat replies. Time of day is `yyyy-MM-dd HH:mm`; a machine timestamp
  stays ISO 8601 with `T` and `Z` or an offset.
- Formats are never mixed inside one column or one field.
- One line each for the exemptions: identifiers that contain a date (session tags, branch names,
  backup stamps), names generated by tools the user does not control, existing filenames,
  evidence and files the project did not write, and machine fields an external system requires in
  ISO 8601.
- A pointer that a project session brings existing data into line by following the conversion
  prompt it is given, rather than rewriting files on its own initiative.

The section SHALL NOT name any person, machine or project, so it reads correctly for any
installer.

#### Scenario: `date-format` section installed
- **WHEN** the `date-format` section is written or updated in the user-level CLAUDE.md
- **THEN** it contains the filename, formal-letter and everything-else clauses, the time-of-day
  rule, the no-mixing rule and the exemptions, inside its own `<!-- CCST:date-format START/END -->`
  sentinel pair

#### Scenario: Section text carries no personal identifiers
- **WHEN** the `date-format` section body is inspected
- **THEN** it contains no personal name, email address, home-directory path or machine name

### Requirement: Installing records what it wrote
When `install_claude_md` writes a managed section block, it SHALL record a hash of the written block text, keyed by the target CLAUDE.md path and the section id, in the shared sessions store. It SHALL NOT record anything on a dry run, and SHALL remove the record when the section is uninstalled.

#### Scenario: Record written on apply
- **WHEN** a section is installed or replaced with `--apply`
- **THEN** the hash of that block's text is recorded for that file and section

#### Scenario: Dry run records nothing
- **WHEN** install runs without `--apply`
- **THEN** no hash is recorded or changed

#### Scenario: Uninstall clears the record
- **WHEN** a section is uninstalled with `--apply`
- **THEN** its recorded hash is removed

### Requirement: Hand-edited blocks are backed up before overwrite
Before replacing an existing managed block with different text, or removing it on uninstall, install and uninstall SHALL compare the existing block with the recorded hash. When the block does not match the recorded hash (including when no hash is recorded), install SHALL save the existing block text as a backup, retrievable by id, before overwriting it. A block that matches the recorded hash is an out-of-date template, not a customisation, and SHALL be replaced without a backup. A dry run SHALL report that a backup would be taken and SHALL NOT write one. If the sessions store cannot be used (corrupt, locked or unwritable), the install or uninstall SHALL still proceed and the result SHALL carry the reason the text could not be saved.

#### Scenario: Hand-edited block is backed up
- **WHEN** a managed block was edited by hand after ccst wrote it and install replaces it with `--apply`
- **THEN** the pre-replacement block text is stored as a backup and then replaced

#### Scenario: Out-of-date template is not treated as an edit
- **WHEN** the block on disk equals the text ccst last wrote but the current template differs
- **THEN** the block is replaced and no backup is stored

#### Scenario: No record yet
- **WHEN** a differing block has no recorded hash (first run after this feature ships)
- **THEN** the block is backed up before replacement

#### Scenario: Dry run
- **WHEN** install runs without `--apply` against a hand-edited block
- **THEN** the result says a backup would be taken and no backup or file change is made

#### Scenario: Uninstall of a hand-edited block
- **WHEN** uninstall with `--apply` removes a hand-edited block
- **THEN** its text is backed up first and the removal is reported with the backup id

#### Scenario: Unusable store
- **WHEN** the sessions store cannot be opened or written during an apply
- **THEN** the CLAUDE.md change still happens and the warning says the previous text could not be saved

### Requirement: Overwrites of hand-edited blocks are reported
Each overwrite that took a backup SHALL appear in the install result with the section id and backup id. The claude-md step of `ccst install-everything` SHALL print a warning line for each, and the automatic post-upgrade sync SHALL print the same information to stderr, never stdout.

#### Scenario: Warning on explicit install
- **WHEN** `ccst claude-md install --apply` overwrites a hand-edited block
- **THEN** the output names the section and the backup id and says the previous text can be read with `ccst claude-md backups show`

#### Scenario: Warning on auto-sync
- **WHEN** the automatic sync overwrites a hand-edited block
- **THEN** a warning naming the section and backup id is written to stderr and stdout is unchanged

### Requirement: Doctor warns about pending hand edits
`ccst doctor` SHALL include a check that WARNs, naming the section, for each installed managed block whose text differs from both the current template and the recorded hash. It SHALL be OK when every installed block matches the template or the recorded hash.

#### Scenario: Pending hand edit
- **WHEN** a managed block in the CLAUDE.md differs from the template and from its recorded hash
- **THEN** the doctor check WARNs naming that section and saying the next install will back it up and overwrite it

#### Scenario: No drift
- **WHEN** every installed block matches the template
- **THEN** the doctor check is OK

### Requirement: Backed-up blocks can be listed and read
`ccst claude-md backups list` SHALL list stored backups (id, timestamp, file, section). `ccst claude-md backups show <id>` SHALL print the stored block text, and SHALL fail with a clear message for an unknown id. Both SHALL fail with a message pointing to `ccst repair sessions` when the store is corrupt, rather than reporting no backups.

#### Scenario: List and show
- **WHEN** a backup exists and the user runs `list` then `show <id>`
- **THEN** the backup appears in the list and `show` prints exactly the backed-up block text

#### Scenario: Unknown id
- **WHEN** `show` is given an id that does not exist
- **THEN** it exits non-zero with a message naming the id

### Requirement: The fragment documents when and how to dispatch agents
The `agents` section SHALL say when to dispatch a subagent and when to work inline, when to run one in the foreground or in
the background, and that by default at most 3 long-running agents run at once. It SHALL say that these rules apply with or
without a session directory. It SHALL address any installer, naming no person and no skill that this package does not ship, and SHALL NOT claim that a hook enforces the
limit.

#### Scenario: More than 3 long-running agents are wanted
- **WHEN** a session following the section has more than 3 long-running agents to run
- **THEN** the section tells it to start 3 in the background, tell the user how to lift the limit, and dispatch the next as each finishes

#### Scenario: The user lifts the limit
- **WHEN** the user says "run all at once" or "no throttle"
- **THEN** the section says that this covers that request only, and "no throttle for this session" the whole session

#### Scenario: Short agents
- **WHEN** the agents are short lookups or one-shot reviews
- **THEN** the section says that they do not count towards the limit

#### Scenario: Waiting for a background agent
- **WHEN** an agent runs in the background
- **THEN** the section says not to poll it

#### Scenario: Another number is set
- **WHEN** the user, or a limit the project states, gives another number
- **THEN** the section says that this number replaces the default of 3

#### Scenario: A skill requires a subagent
- **WHEN** a skill or instruction requires a subagent for work that looks small enough to do inline
- **THEN** the section says that the requirement still applies

### Requirement: An optional section gives the reply format
The registry SHALL include an optional `reply-format` section. It SHALL tell the session to start every final response with a line of 70 `#` and
a `RESP<N> - <date> <time>` line, to number every point from `<N>`, to put questions first with numbered answers, and never to reuse a number.

#### Scenario: Installed by name
- **WHEN** `ccst claude-md install --section reply-format --apply` runs
- **THEN** the section is added and the others are unchanged

### Requirement: The user is asked about an optional section
An automatic sync and `ccst install-everything --apply` SHALL offer each optional section that the user's `CLAUDE.md` lacks and the user has not
declined. When stdin and stderr are terminals they SHALL ask, on stderr. Otherwise they SHALL print one line that says how to add and
how to decline it, and change nothing. A dry run, and a run with a target of its own, SHALL offer nothing.

#### Scenario: Yes
- **WHEN** the user answers `y`
- **THEN** the section is added

#### Scenario: No
- **WHEN** the user answers `n`
- **THEN** nothing is added, and neither a later upgrade nor `ccst doctor` brings it up again until the user un-mutes `claude-md:reply-format`

#### Scenario: No clear answer
- **WHEN** the user presses Enter, types something else or interrupts the question
- **THEN** nothing is added or remembered, and the command the user ran goes on

#### Scenario: From a hook or a scheduled job
- **WHEN** the sync runs without a terminal
- **THEN** one line goes to stderr, stdout is unchanged, and piped input is not read

### Requirement: Doctor names an optional section that is not installed
`ccst doctor` SHALL WARN `claude-md:<section>` for an optional section that is not installed, with the commands that add and decline it, and
SHALL be OK once it is installed.

#### Scenario: Not chosen yet
- **WHEN** the section is neither installed nor declined
- **THEN** the WARN gives both commands

### Requirement: The fragment gives the whole claim command
The `messaging` section SHALL give the claim command with its required `--uuid` and `--session` options, and SHALL say where a session finds its own
values. The digest SHALL give the same form wherever it names the command.

#### Scenario: A session follows the section
- **WHEN** a session claims a message with the command as the section gives it, with the values filled in
- **THEN** the command runs
