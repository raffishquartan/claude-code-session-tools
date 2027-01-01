## MODIFIED Requirements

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
