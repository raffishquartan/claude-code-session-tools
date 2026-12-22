## MODIFIED Requirements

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

### Requirement: Per-project profile
The skill SHALL define the profile's shape (reading list, sources to sweep and the mirror skill for
each, standing rules, time and money budgets, concurrency cap, look-ahead window) and where the
project keeps it: `prompts/orchestration.md` in the project when it is filled in (at least one field
no longer reads `<fill in>`), otherwise, as before, a file named in the project CLAUDE.md, then
`orchestration-profile.md` in the project root. A field whose text is still `<fill in>` SHALL count as
unanswered. When the profile or a field is missing it SHALL ask the user for it once, offer to save the
answers (into `prompts/orchestration.md` when the profile lives there), and proceed with stated
defaults. Rules in the profile add to the skill's standing rules and never override them.
Project-specific rules stay in the project; the skill carries none. The skill SHALL ship
`references/default-prompt.md`, a fill-in default with one section per profile field and no
project-specific content.

#### Scenario: No profile
- **WHEN** the project has no profile
- **THEN** the skill asks once for the fields, offers to save them, and continues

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
