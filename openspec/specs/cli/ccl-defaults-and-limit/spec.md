# cli/ccl-defaults-and-limit Specification

## Purpose
Defines the default ordering and limit of the `ccl` listing and how `ccs` list mode combines `--limit` with each `--order-by` value, so the help text and the behaviour agree.

## Requirements

### Requirement: ccl defaults to active ordering and announces it
`ccl` SHALL run `ccs` with `CCS_CCL_DEFAULTS=1` and add no flags itself. When `ccs` is in list mode (no search query) with that variable set and neither `--order-by` nor `--sort` was given (argparse abbreviations included), it SHALL use `--order-by active` and print `ccl: --order-by not given, defaulting to --order-by active` to stderr. This holds with and without `--global`. In a search, and when the variable is unset, no default is applied. `ccl-global` and `ccl-recent` do not set the variable.

#### Scenario: Bare ccl
- **WHEN** `ccl` is run with no arguments
- **THEN** sessions are listed by activity and stderr carries the ordering notice

#### Scenario: Explicit order
- **WHEN** `ccl --order-by update` is run
- **THEN** `--order-by update` is used and no ordering notice is printed

#### Scenario: Explicit sort
- **WHEN** `ccl --sort alpha` is run
- **THEN** sessions are listed alphabetically and no ordering notice is printed

#### Scenario: Search
- **WHEN** `ccl foo` is run
- **THEN** every session in scope is searched, no default is applied and no notice is printed

### Requirement: ccl defaults to a limit of 10 and announces it
When `ccs` is in list mode with `CCS_CCL_DEFAULTS=1` and no limit was given (abbreviations included), it SHALL use a limit of 10 and print `ccl: --limit not given, defaulting to --limit 10 (use --limit N to change)` to stderr. When a limit is given, no default is applied and no such notice is printed. In a search no limit is applied.

#### Scenario: Bare ccl
- **WHEN** `ccl` is run with no arguments
- **THEN** at most 10 sessions are listed and stderr carries the limit notice

#### Scenario: Explicit limit
- **WHEN** `ccl -n 3` is run
- **THEN** 3 sessions are listed and no limit notice is printed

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
