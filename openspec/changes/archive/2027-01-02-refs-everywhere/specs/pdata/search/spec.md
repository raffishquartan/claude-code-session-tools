## MODIFIED Requirements

### Requirement: Search is read-only and sees only live records
`ccst pdata search` SHALL NOT write to the project's store, create a store that does not exist, or return soft-deleted records. A project with no store SHALL be rejected with an error naming the project.

#### Scenario: Soft-deleted record is not returned
- **WHEN** a record whose content contains `alice` has been soft-deleted and the search is `--text alice`
- **THEN** that record is not in the output

#### Scenario: Missing store is not created
- **WHEN** project `example` has no store and the search is `--project project:example --group notes --text x`
- **THEN** the command exits non-zero naming `example`, and no store file exists afterwards

### Requirement: Contradictory or empty requests are rejected
The verb SHALL exit 2 with a message naming the problem, before reading any record, when: no predicate is given (none of `--text`, `--regex`, `--where`, `--since`, `--until`); `--text` and `--regex` are both given or either is empty; the regex does not compile; `--case-sensitive`, `--not-text`, `--fields` or `--snippet` are given without `--text` or `--regex`; `--snippet` is combined with `--not-text` or `--count-only`; `--count-only` is combined with `--select`, `--sort`, `--desc` or `--limit`; `--desc` is given without `--sort`; `--since` or `--until` is given without `--date-field`, or `--date-field` without either; `--since` is later than `--until`; `--limit` or `--snippet` is not a positive integer; or a named field is unknown. Unknown-field errors SHALL list the valid fields. A field named in `--where`, `--sort` or `--date-field` SHALL exist in every searched group; a field named in `--fields` or `--select` SHALL exist in at least one.

#### Scenario: No predicate
- **WHEN** the search is `--project project:example --group notes` with no other filter
- **THEN** the command exits 2 saying a predicate is required

#### Scenario: Text and regex together
- **WHEN** the search gives both `--text a` and `--regex b`
- **THEN** the command exits 2

#### Scenario: Invalid regex
- **WHEN** the search is `--regex '('`
- **THEN** the command exits 2 naming the regex error

#### Scenario: Unknown field lists valid fields
- **WHEN** the search is `--text a --fields nosuch`
- **THEN** the command exits 2 with an error naming `nosuch` and the group's fields
