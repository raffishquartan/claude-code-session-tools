# cli/ccl-defaults-and-limit Specification

## Purpose
Defines the default ordering and limit of the `ccl` listing and how `ccs` list mode combines `--limit` with each `--order-by` value, so the help text and the behaviour agree.

## Requirements

### Requirement: ccl defaults to active ordering and announces it
When `ccl` is run without `--order-by`, it SHALL pass `--order-by active` to `ccs` and print `ccl: --order-by not given, defaulting to --order-by active` to stderr. When `--order-by` is given (as `--order-by X` or `--order-by=X`), `ccl` SHALL NOT add one and SHALL print no such notice. This holds with and without `--global`.

#### Scenario: Bare ccl
- **WHEN** `ccl` is run with no arguments
- **THEN** `ccs` receives `--order-by active` and stderr carries the ordering notice

#### Scenario: Explicit order
- **WHEN** `ccl --order-by update` is run
- **THEN** `ccs` receives `--order-by update` once and no ordering notice is printed

### Requirement: ccl defaults to a limit of 10 and announces it
When `ccl` is run without `-n`, `-nN`, `--limit` or `--limit=N`, it SHALL pass `--limit 10` to `ccs` and print `ccl: --limit not given, defaulting to --limit 10 (use --limit N to change)` to stderr. When a limit is given, `ccl` SHALL NOT add one and SHALL print no such notice.

#### Scenario: Bare ccl
- **WHEN** `ccl` is run with no arguments
- **THEN** `ccs` receives `--limit 10` and stderr carries the limit notice

#### Scenario: Explicit limit
- **WHEN** `ccl -n 3` is run
- **THEN** `ccs` receives `-n 3` and no `--limit` is added

### Requirement: ccs list mode honours --limit for every ordering
In list mode (no search query), `ccs --limit N` SHALL show the first N sessions in the chosen order for each of `--order-by start`, `update`, `opened` and `active` and when `--order-by` is absent. In a search (a query is given), `--limit` SHALL still require `--order-by opened` or `active`, and the error SHALL say it applies to a search.

#### Scenario: Update order with limit
- **WHEN** `ccs --order-by update --limit 2` is run in a project with five sessions
- **THEN** exactly the two most recently modified sessions are listed

#### Scenario: Start order with limit
- **WHEN** `ccs --order-by start --limit 3` is run in a project with five sessions
- **THEN** exactly the three newest-by-start sessions are listed

#### Scenario: Search with an unindexed order
- **WHEN** `ccs sess --order-by start --limit 3` is run
- **THEN** it exits 2 with an error saying `--limit` in a search requires `--order-by opened` or `--order-by active`

### Requirement: updated is an alias for update
`ccs --order-by updated` SHALL behave exactly as `--order-by update`.

#### Scenario: Alias
- **WHEN** `ccs --order-by updated` is run
- **THEN** the output equals that of `ccs --order-by update`
