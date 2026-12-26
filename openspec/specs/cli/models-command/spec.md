# cli/models-command Specification

## Purpose

Tells an installer when the advice in the `select-agent-model` skill is older than the published Claude
models, through a record of the reviewed models, `ccst models status`, `ccst models check` and a weekly job.

## Requirements

### Requirement: A record of the reviewed models
`skills/select-agent-model/reviewed-models.json` SHALL hold the review date and one model id for each
model family the Agent tool offers. Each id SHALL equal the newest model of that family in the pricing
table (`family_fallbacks`), and a test SHALL fail when they differ.

#### Scenario: The pricing table gains a newer model
- **WHEN** `family_fallbacks.opus` changes and the record does not
- **THEN** the test fails and its message says to review the skill

### Requirement: Status shows the record without the network
`ccst models status` SHALL print the review date, each family's reviewed id and whether the check is
on, naming `CCST_NO_UPDATE_CHECK` when that switches it off, SHALL make no request and SHALL exit 0.

#### Scenario: Status
- **WHEN** `ccst models status` runs offline
- **THEN** it prints every recorded family with its id and the review date, and exits 0

### Requirement: Check compares the record with the published list
`ccst models check` SHALL read the current models from the `Claude API ID` row of
`https://platform.claude.com/docs/en/models/overview.md`. It SHALL print one line per difference: a
family with a newer version, a family the record does not have, and a recorded family no longer listed.
It SHALL exit 0 when there is no difference and 3 when there is one, and then say how to act: upgrade
ccst, or review the skill if already on the latest version. An older published version is not a difference.

#### Scenario: Up to date
- **WHEN** the page lists the recorded ids
- **THEN** one line says the skill is up to date with its review date, and the exit code is 0

#### Scenario: A newer model
- **WHEN** the page lists `claude-sonnet-5-7` and the record has `claude-sonnet-5-6`
- **THEN** a line names both ids, the output names `select-agent-model`, and the exit code is 3

#### Scenario: Versions compare as numbers
- **WHEN** the page lists `claude-opus-5-10` and the record has `claude-opus-5-9`
- **THEN** it is reported as newer

#### Scenario: A new family
- **WHEN** the page lists a family the record does not have
- **THEN** a line names it and the exit code is 3

#### Scenario: A family disappears
- **WHEN** the page has no `haiku` model
- **THEN** a line says the recorded id is no longer listed and the exit code is 3

### Requirement: A failed check is never reported as up to date
When the request fails, is not answered with status 200, or the page has no readable `Claude API ID`
row, `ccst models check` SHALL say on stdout that it could not check and why, and SHALL exit 4. Stdout,
because the job runner discards stderr of a run that did not crash. A row naming two models of one
family is not readable.

#### Scenario: Offline
- **WHEN** the request raises a connection error
- **THEN** stdout says the check could not run and the exit code is 4

#### Scenario: The page changed shape
- **WHEN** the page has no `Claude API ID` row, or the row has a cell that is not a plain model id
- **THEN** stdout says the page could not be read and the exit code is 4

### Requirement: The check respects the opt-out and sends nothing about the user
With `CCST_NO_UPDATE_CHECK` set to a value other than empty or `0`, `ccst models check` SHALL make no
request, say it is off and exit 0. `CI` SHALL NOT switch it off: the command only runs when asked
for. Otherwise the only header ccst sets SHALL be the generic User-Agent
the update check uses. Only plain model ids SHALL be printed from the page.

#### Scenario: Opted out
- **WHEN** `CCST_NO_UPDATE_CHECK=1`
- **THEN** no request is made, the output names the variable and the exit code is 0

#### Scenario: Request headers
- **WHEN** the check runs against a recording stub
- **THEN** the only header ccst sets is the User-Agent `claude-code-session-tools-update-check`

### Requirement: The check runs weekly
CCST's bundled jobs SHALL include `agent-model-review-weekly`, running `ccst models check` every 7 days.
Exit codes 0, 3 and 4 SHALL count as completed runs, so an outdated skill or an offline laptop never
suspends the job. Exit codes 1 and 2 SHALL count as failures, because an unhandled Python error and a
usage error produce them.

#### Scenario: Found something for weeks
- **WHEN** the check exits 3 on twelve consecutive runs
- **THEN** the job is still enabled

#### Scenario: The command itself breaks
- **WHEN** the check exits 1 with a traceback
- **THEN** the digest shows a failed run
