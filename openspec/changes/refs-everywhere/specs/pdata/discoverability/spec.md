## MODIFIED Requirements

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
