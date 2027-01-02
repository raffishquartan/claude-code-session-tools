# pdata/discoverability Specification

## Purpose
Defines how `ccst pdata` shows what it prints and what it accepts: `--format` on read verbs, the
`Output:` section of each verb's help, and errors for unknown field names.

## Requirements

### Requirement: Read verbs offer machine-readable output
`ccst pdata get`, `list`, `query`, `schema list` and `schema show` SHALL accept
`--format table|json|csv`, defaulting to `table`, and `get`, `schema list` and `schema show` table
output SHALL be unchanged. `get --format json` SHALL print a one-element array with the same keys as
`list`. `schema list` rows SHALL carry `record_group`, `row_count`, `max_updated_at`,
`has_extension_table`; `schema show` rows `source`, `name`, `type`, `description`, `added_at`.

#### Scenario: get as JSON
- **WHEN** `get --id <id> --format json` runs for an existing record
- **THEN** stdout is a one-element JSON array whose object equals that record's entry in `list --format json`

#### Scenario: get of a missing record
- **WHEN** `get --format json` names an unknown id
- **THEN** the command exits 1 with nothing on stdout

#### Scenario: Empty schema list
- **WHEN** `schema list --format json` runs on a project with no groups
- **THEN** stdout is `[]`

#### Scenario: get as CSV
- **WHEN** `get --format csv` runs for an existing record
- **THEN** stdout is the header and one row

#### Scenario: schema list as CSV
- **WHEN** `schema list --format csv` runs
- **THEN** `has_extension_table` is `true` or `false`, and a project with no groups prints the header only

#### Scenario: schema show as CSV
- **WHEN** `schema show --group notes --format csv` runs
- **THEN** the first line is `source,name,type,description,added_at` and each column is one row

### Requirement: CSV output of list and query has a stable shape
`list` and `query --format csv` SHALL print a header of the base columns and the group's extension
fields even when no record matches, use LF endings and add no blank line.

#### Scenario: Empty result
- **WHEN** `list --format csv` runs on a group with no records
- **THEN** stdout is the header line only

#### Scenario: Non-empty result
- **WHEN** `query --format csv` matches one record
- **THEN** stdout is the header and one row, ending in one newline

### Requirement: Unknown field errors name the valid fields
`add` and `update` with an unregistered `--field` SHALL exit 2, write nothing, and name the unknown
fields, the registered fields with types (or `(none)`), and the `schema show` command for that
project and group. `query --where` on an unknown field SHALL exit 2 listing the valid fields.

#### Scenario: Unregistered field on add
- **WHEN** `add --group notes --field recipient=bob` runs and `notes` has `sender:TEXT`
- **THEN** stderr names `recipient`, `sender (TEXT)` and `ccst pdata schema show --project project:<p> --group notes`, and no record is added

#### Scenario: Group with no fields
- **WHEN** the group has no extension fields
- **THEN** stderr says `registered fields: (none)`

#### Scenario: Unknown --where field
- **WHEN** `query --where "zz = 1"` runs
- **THEN** stderr lists the valid fields of the group

### Requirement: Field error hints are safe to follow
The `add-field` command SHALL be suggested only when an unknown name is one `add-field` accepts.
Base column names SHALL be pointed to their own flag and other names reported as invalid. For a
group with no record and no extension table the error SHALL say it does not exist, list the existing
groups and not suggest `add-field`.

#### Scenario: Base column passed as a field
- **WHEN** `add --field content=x` runs
- **THEN** stderr says to use `--content` and does not suggest `add-field`

#### Scenario: Invalid field name
- **WHEN** `add --field my-field=x` runs
- **THEN** stderr says `my-field` is not a valid field name and does not suggest `add-field`

#### Scenario: Mistyped group
- **WHEN** `add --group noets --field sender=x` runs and no group `noets` exists
- **THEN** stderr says it does not exist, lists the existing groups, does not mention `add-field`, and no group is created

### Requirement: Help describes output
The `--help` of every `ccst pdata` verb and subverb SHALL end with an `Output:` section describing
what it prints, and SHALL keep long descriptions wrapped.

#### Scenario: Every verb
- **WHEN** the parser tree under `pdata` is walked
- **THEN** every leaf parser's help contains `Output:` and no line is longer than 90 characters at 80 columns
