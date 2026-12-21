# pdata/limit-truncation Specification

## Purpose
Defines how row limits on `ccst pdata list`, `query` and `search` behave: the notice for a cut result, taking the newest records, and limit validation.

## Requirements

### Requirement: A cut result is reported
When `--limit` on `ccst pdata list`, `query` or `search` leaves matching records out, the command
SHALL print one line on stderr giving the limit, the number of rows shown and the number of matching
records. Stdout and the exit code SHALL be the same as without the notice.

#### Scenario: Count of a cut result
- **WHEN** 3 records match and `list --limit 2` runs
- **THEN** stderr reports 2 of 3 and the exit code is 0

### Requirement: The notice says what is missing
For `list` and `query` the notice SHALL say the newest are missing and name `--newest`; for `search`
without `--sort`, that later rows and groups are missing and name `--sort created_at --desc`; for
`search` with `--sort`, only the counts.

#### Scenario: list cut by the limit
- **WHEN** a group holds 3 records created in different seconds and `list --limit 2` runs
- **THEN** stdout holds the 2 oldest, stderr reports 2 of 3 and names `--newest`, and the exit code is 0

#### Scenario: Nothing left out
- **WHEN** 2 records match and the limit is 2, or no limit is given
- **THEN** nothing is printed on stderr

#### Scenario: Filtered query
- **WHEN** 3 of 5 records match `--where` and `query --limit 2` runs
- **THEN** the notice reports 2 of 3

#### Scenario: search across groups
- **WHEN** two groups each hold 2 matching records and `search --limit 2` runs
- **THEN** the notice reports 2 of 4 and says later rows and groups are missing

#### Scenario: Sorted search
- **WHEN** the same search adds `--sort created_at --desc`
- **THEN** the notice reports 2 of 4 and says nothing about which rows are missing

### Requirement: The newest records can be requested
`list` and `query` SHALL accept `--newest N`, returning the N most recently created records that
match every other filter, printed oldest first, with no truncation notice. Among records created in
the same second the choice SHALL be stable and SHALL follow the order `list` prints them in.

#### Scenario: Newest of a group
- **WHEN** records `first`, `second`, `third` were created in successive seconds and `list --newest 2` runs
- **THEN** `second` then `third` are printed

#### Scenario: Newest of a filtered set
- **WHEN** `query --where ... --newest 1` runs
- **THEN** only the latest record matching the filter is printed

### Requirement: Limit values are validated
`list` and `query` SHALL exit 2 with an error naming the flag when `--limit` or `--newest` is below
1, or when both are given.

#### Scenario: Zero
- **WHEN** `list --limit 0` or `query --newest 0` runs
- **THEN** the command exits 2 and prints no rows

#### Scenario: Both flags
- **WHEN** `list --limit 5 --newest 5` runs
- **THEN** the command exits 2
