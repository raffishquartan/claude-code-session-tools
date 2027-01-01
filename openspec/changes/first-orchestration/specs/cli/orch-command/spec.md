## MODIFIED Requirements

### Requirement: Dry run runs every check of a real start
`ccp --dry-run [PROJECT]` SHALL run the same checks in the same order as a real start (project, tag rule and
collision, prompt, existing profile, `claude` on `PATH`), except the terminal requirement, and on success SHALL print the
project, prompt state, tag, session folder, launch command and message, creating and launching nothing.

#### Scenario: Dry run succeeds
- **WHEN** everything is valid and `ccp --dry-run project-alpha` runs, even with stdout redirected
- **THEN** the report is printed and nothing is created or launched

#### Scenario: Dry run fails where a launch would
- **WHEN** the prompt file is empty
- **THEN** the dry run exits 1 with the same message as a real start

#### Scenario: Dry run of a first orchestration
- **WHEN** the project has no prompt
- **THEN** the report shows the prompt as missing and the first-orchestration message, and nothing is created

## REMOVED Requirements

### Requirement: A missing prompt is offered, never created silently
**Reason**: The first session writes the prompt with the user, so there is no empty default to offer.
**Migration**: `ccp init PROJECT` still writes the default. See `cli/first-orchestration`.
