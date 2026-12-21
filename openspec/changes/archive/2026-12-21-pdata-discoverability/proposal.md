## Why

Sessions using `ccst pdata` have failed by guesswork: passing `--format json` to a verb that has no
such flag, passing `--field` names that were never registered, and parsing output whose shape they
had assumed. Observed on this branch, against a temporary store:

- `get --format json` fails with `ccst: error: unrecognized arguments: --format json`. `get` only
  prints a table; `schema list` and `schema show` also have no machine-readable output.
- `add --field recipient=bob` fails with `unregistered field(s) for group 'notes': ['recipient'] —
  run 'ccst pdata schema add-field' first`, which names neither the registered fields nor
  `schema show`. `query --where "zz = 1"` names no valid field either, unlike `search`.
- `list` and `query` print a blank line, with no header, for an empty CSV result (`search` prints the
  header), and add an extra blank line after a non-empty one.
- No verb's `--help` says what it prints.

## What Changes

- `get`, `schema list` and `schema show` take `--format table|json|csv`. The default stays `table`
  and table output is byte-for-byte unchanged.
- An unregistered `--field` on `add` or `update` names the registered fields with their types, the
  `schema show` command and the `add-field` command. A `query --where` on an unknown field lists the
  valid fields, in the form `search` already uses.
- Every `pdata` verb's `--help` ends with an `Output:` section.
- `list` and `query` CSV output always has the header row and no trailing blank line.
- README gets one table of output shapes.

## Capabilities

### New Capabilities
- `pdata/discoverability`: output shapes, `--format` on read verbs, help text and field errors.

### Modified Capabilities

None.

## Impact

`cli/ccst.py`, `lib/pdata/service.py`, `lib/pdata/repository.py`, a new
`lib/pdata/output_help.py`, README, CHANGELOG, one line of
`pm-pdata-do-update-consuming-skills`. No schema or data change. Behaviour change for a parser of
`list`/`query --format csv`: an empty result is now a header row instead of a blank line.

## Non-goals

`--format` on maintenance verbs (`verify`, `dump`, `rehydrate`, `resolve`, `sync-check` and the
others, whose output is a status report; `readiness-scan` already has `--format`), changing any table
layout, changing `schema show` on a group that does not exist (it prints the base columns and exits
0, which the shipped mirror references rely on).
