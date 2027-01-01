## ADDED Requirements

### Requirement: The first orchestration reviews the project and agrees a prompt
`ccp PROJECT` SHALL start the session with a message to follow the skill's `references/first-orchestration.md` when the project has no
`prompts/orchestration.md` or only the untouched default. The command SHALL write no prompt. The session SHALL review how the project already works,
propose a prompt, write it only when the user agrees, and then go on with the orchestration.

#### Scenario: no prompt
- **WHEN** `ccp project-alpha` runs in a terminal and the project has no prompt
- **THEN** nothing is asked or written, and the session's first message names `first-orchestration.md`

#### Scenario: untouched default
- **WHEN** the prompt equals the default
- **THEN** the same happens

### Requirement: An unattended first run leaves a draft
`ccp run` SHALL, in a project without a prompt, draft or older profile, tell the session to work by the default and to write
`prompts/orchestration.draft.md` before it reads a message.

#### Scenario: started by a program
- **WHEN** `ccp run project-alpha` runs in such a project
- **THEN** the prompt holds the default and asks for the draft, and `prompts/orchestration.md` is not written

#### Scenario: a draft waits already
- **WHEN** `prompts/orchestration.draft.md` exists
- **THEN** no new one is asked for

### Requirement: A draft is named until the user has dealt with it
While `prompts/orchestration.draft.md` exists, `ccp PROJECT` SHALL say so and tell the session to offer a review; `ccp run` and `ccp status` SHALL tell the
user to start `ccp PROJECT` in a terminal, in JSON as `notice`. No session SHALL follow a draft. The session SHALL change the prompt and take the draft
away only as the user says.

#### Scenario: a program starts a run
- **WHEN** a draft exists and `ccp run project-alpha --json` runs
- **THEN** `notice` names the draft and the command to start

#### Scenario: both files
- **WHEN** both files exist and `ccp project-alpha` runs
- **THEN** the orchestration uses `prompts/orchestration.md`, and the session offers to go through the differences
