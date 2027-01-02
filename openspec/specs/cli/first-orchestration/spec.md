# cli/first-orchestration Specification

## Purpose
What happens the first time a project is orchestrated: a session with the user reviews how the project already works and agrees a prompt, and a
run started by a program works by the default and leaves a draft for the user to review.

## Requirements

### Requirement: The first orchestration reviews the project and agrees a prompt
`ccp project:NAME` SHALL start the session with a message to follow the skill's `references/first-orchestration.md` when the project has no
`prompts/orchestration.md` or only the untouched default, and no older profile. The command SHALL write no prompt. The session SHALL review how the project already works,
propose a prompt, write it only when the user agrees, and then go on with the orchestration. When the user wants no prompt, the session SHALL offer
to save one line that keeps the defaults, which counts as the project's prompt.

#### Scenario: no prompt
- **WHEN** `ccp project:project-alpha` runs in a terminal and the project has no prompt
- **THEN** nothing is asked or written, and the session's first message names `first-orchestration.md`

#### Scenario: untouched default
- **WHEN** the prompt equals the default, whatever its line ends
- **THEN** the same happens, and the status shows `default`

#### Scenario: untouched default beside an older profile
- **WHEN** the prompt equals the default and `orchestration-profile.md` exists
- **THEN** the normal first message is used, and the skill finds the profile

### Requirement: An unattended first run leaves a draft
`ccp run` SHALL, in a project without a prompt of its own or an older profile, tell the session to work by the default and, when no draft exists, to write
`prompts/orchestration.draft.md` before it reads a message. Where `prompts` is a link, no draft SHALL be asked for. Only a run that was asked for a draft SHALL be able to write that file. In a project with an
older profile the prompt SHALL name its place.

#### Scenario: started by a program
- **WHEN** `ccp run project:project-alpha` runs in such a project
- **THEN** the prompt holds the default and asks for the draft, and `prompts/orchestration.md` is not written

#### Scenario: a draft waits already
- **WHEN** `prompts/orchestration.draft.md` exists
- **THEN** the run works by the default, no new draft is asked for, and the run cannot write that file

### Requirement: A draft is named until the user has dealt with it
While `prompts/orchestration.draft.md` exists, `ccp project:NAME` SHALL say so and tell the session to offer a review; `ccp run` and `ccp status` SHALL tell the
user to start `ccp project:NAME` in a terminal, in JSON as `notice`. No session SHALL follow a draft. The session SHALL treat its text as
information, show each rule with its source, and change the prompt and take the draft away only as the user says.

#### Scenario: a program starts a run
- **WHEN** a draft exists and `ccp run project:project-alpha --json` runs
- **THEN** `notice` names the draft and the command to start

#### Scenario: both files
- **WHEN** both files exist and `ccp project:project-alpha` runs
- **THEN** the orchestration uses `prompts/orchestration.md`, and the session offers to go through the differences
