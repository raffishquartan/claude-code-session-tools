## MODIFIED Requirements

### Requirement: Groups are searched together and named in each row
`--group` SHALL be repeatable; every named group is searched in one call, and every result row SHALL carry its `record_group`. A group that has neither records nor an extension table SHALL be rejected with an error listing the existing groups; a group with a schema but no records is searched and yields nothing.

#### Scenario: Multi-group search
- **WHEN** groups `notes` and `letters` each have one record mentioning `alice` and the search is `--group notes --group letters --text alice`
- **THEN** both records are returned, each with its own `record_group`

#### Scenario: Unknown group
- **WHEN** the search names `--group nosuch`
- **THEN** the command exits 2 with an error naming `nosuch` and the existing groups
