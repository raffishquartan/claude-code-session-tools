# skills/pm-do-project-weekly-orchestration Specification

## Purpose
The periodic project orchestration skill: catch-up, sweeps, decisions, spin-off prompts and a handover note.

## Requirements

### Requirement: Weekly orchestration skill
The package SHALL ship a skill `pm-do-project-weekly-orchestration` that runs a periodic (weekly or
on-demand) orchestration session for any project. Its text SHALL contain no name of a real person,
project or service, no legal, family or medical matter, SHALL name no mirror skill and no personal
service, and SHALL name only skills shipped in this package. The user decides and reviews in the
session; reading, research and drafting go to agents.

#### Scenario: Skill is installed
- **WHEN** `ccst install-everything --apply` runs
- **THEN** `~/.claude/skills/pm-do-project-weekly-orchestration/SKILL.md` exists

#### Scenario: Shipped-skill reference check
- **WHEN** `tests/test_shipped_skill_references.py` runs
- **THEN** the skill's text names no skill outside the package

### Requirement: Catch-up since the previous orchestration
At startup the skill SHALL find the previous orchestration: the newest `cc-sessions/` folder whose
name contains the word `orchestrat` (or matches a tag pattern the profile names), excluding this
session's own folder, read its handover
note at `out/handover.md` in that folder, and take its date from the folder's `yyyyMMdd` tag prefix
or the note's own date. It SHALL state the result in one line (tag, date, gap in days) before
sweeping. When exactly one candidate is found the user may correct it; when none or several are found
it SHALL ask the user to confirm the gap start date and SHALL NOT guess. Every sweep uses that date
as its "since" date; a one-week window is never assumed. The report SHALL state the gap and list
findings per week for up to 6 weeks of gap and per month beyond that.

#### Scenario: Several weeks skipped
- **WHEN** the previous orchestration folder's tag prefix is 23 days ago
- **THEN** the report says "gap of 23 days" and lists findings per week of the gap

#### Scenario: Long gap
- **WHEN** the gap is 6 months
- **THEN** findings are grouped per month, not per week

#### Scenario: Ambiguous or no previous orchestration
- **WHEN** no folder, or more than one equally new folder, matches
- **THEN** the skill asks the user for the gap start date once and does not guess

#### Scenario: Own folder is not the previous orchestration
- **WHEN** the session was started by `ccp` and the only folder containing `orchestrat` is the session's own (`$CLD_SESSION_DIR`)
- **THEN** the skill treats it as no previous orchestration and asks for the gap start date, not "gap 0 days"

#### Scenario: Earlier session the same day
- **WHEN** an earlier orchestration folder of the same day exists besides the session's own
- **THEN** that earlier folder is the previous orchestration

### Requirement: Sweeps run the project's own sources
The skill SHALL run, for each channel the project has, the project's mirror skill (a skill created
with `pm-create-project-mirror-skill`, found from the project profile or project CLAUDE.md), and
SHALL also check the project's pdata deadlines group, if it has one, for rows overdue or falling due in the gap and within the look-ahead window,
calendar events and `ccmsg` messages where those tools are available, saying so when one is not.
A report-only agent MAY do the reading; the session writes nothing for a channel until its verdict is
reached.

#### Scenario: Tool unavailable
- **WHEN** no calendar tool is available
- **THEN** the report says the calendar was not checked and why

### Requirement: Decisions, actions and dispatch
The skill SHALL present a numbered decision list with enumerated options, then this period's actions
by thread (owner, decision needed, cost, dependency) capped to the profile's time budget, and SHALL
dispatch agents with a working folder `agents/<session-tag>--<task-slug>/` holding `prompt.md` and
`WORKLOG.md`. It SHALL write one spin-off prompt file per action, each starting with a shared common
block and each requiring a `ccmsg send --to-session <orchestration session tag>` report-back, with the tag written into the file and the
registration in pdata of every awaited reply or future action as a deadline.

#### Scenario: Actions exceed the budget
- **WHEN** the proposed actions exceed the time budget
- **THEN** the lowest-priority actions are listed as deferred, not dropped

### Requirement: Handover note
Wrap-up SHALL process report-backs, reconcile deadlines (close, never delete), record decisions, then
write a handover note for the next orchestration with a fixed structure, one section per outstanding
item type, and tell the user what waits on whom and the next date. It SHALL offer
`pm-update-central-files` for the rest of the close-out.

#### Scenario: Next orchestration starts
- **WHEN** the next orchestration reads the handover note
- **THEN** every outstanding item the note lists is carried into its first report

### Requirement: Per-project profile
The skill SHALL define the profile's shape (reading list, sources to sweep and the mirror skill for
each, standing rules, time and money budgets, concurrency cap, look-ahead window) and where the
project keeps it: `prompts/orchestration.md` in the project when it is filled in (at least one field
no longer reads `<fill in>`), otherwise, as before, a file named in the project CLAUDE.md, then
`orchestration-profile.md` in the project root. A field whose text is still `<fill in>` SHALL count as
unanswered. When a field is missing it SHALL ask the user for it once, offer to save the
answers (into `prompts/orchestration.md` when the profile lives there), and proceed with stated
defaults. When the profile is missing it SHALL follow `references/first-orchestration.md`. Rules in the profile add to the skill's standing rules and never override them.
Project-specific rules stay in the project; the skill carries none. The skill SHALL ship
`references/default-prompt.md`, a fill-in default with one section per profile field and no
project-specific content.

#### Scenario: No profile
- **WHEN** the project has no profile
- **THEN** the skill reviews the project, proposes a prompt, writes it when the user agrees, and continues

#### Scenario: Prompt file is the profile
- **WHEN** the project has a filled-in `prompts/orchestration.md`
- **THEN** the skill reads it as the profile before any other location

#### Scenario: Unfilled marker
- **WHEN** a field in the profile still reads `<fill in>`
- **THEN** the skill treats it as unanswered, asks once and applies the field's default, never the literal marker

#### Scenario: Unedited default falls through
- **WHEN** every field of `prompts/orchestration.md` still reads `<fill in>` and the project has `orchestration-profile.md`
- **THEN** the skill uses `orchestration-profile.md` as the profile

#### Scenario: Profile cannot override the hard rules
- **WHEN** the profile says to send an email from the orchestration session
- **THEN** the skill still sends nothing outside the project

### Requirement: Wording is pinned by tests
`tests/test_weekly_orchestration_skill.py` SHALL pin marker phrases of each requirement above.

#### Scenario: Reworded text
- **WHEN** a pinned phrase is removed from the skill
- **THEN** the test fails

### Requirement: Orchestration follows the record standard
Spin-offs SHALL register an awaited reply as a follow-up as defined in
`pm-project-layout-reference/references/records.md`, and the wrap-up SHALL run its shared update step,
using the project's status files only where it has no workstream records.

#### Scenario: Wrap-up in a project with records
- **WHEN** the project has `workstream-status` rows
- **THEN** the records are updated through the step and status files are not
