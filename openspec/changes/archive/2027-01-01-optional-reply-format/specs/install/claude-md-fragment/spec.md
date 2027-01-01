## MODIFIED Requirements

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

## ADDED Requirements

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
