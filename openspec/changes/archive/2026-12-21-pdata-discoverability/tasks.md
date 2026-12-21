## 1. Field errors

- [x] 1.1 Red/green: unregistered `--field` message for add and update (with fields, none, base column)
- [x] 1.2 Red/green: `query --where` unknown field lists valid fields (updates the `unknown field` match in `tests/pdata/test_repository.py`)

## 2. Formats

- [x] 2.1 Exact-string table test written before the change; red/green `get --format json|csv`, not-found unchanged
- [x] 2.2 Exact-string table tests first; red/green `schema list`/`show` `--format`, CSV booleans `true`/`false`
- [x] 2.3 Red/green: `list`/`query` CSV header on empty result, no trailing blank line

## 3. Help and docs

- [x] 3.1 Red/green: `output_help.py`, epilog on every leaf parser, walk test
- [x] 3.2 README output table, `pm-pdata-do-update-consuming-skills` (use `--format json` when parsing `get` or `schema show`), CHANGELOG `[Unreleased]`
- [x] 3.3 Full checks, sync specs, archive, PII check, commit
