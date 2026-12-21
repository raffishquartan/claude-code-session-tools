## Why

`ccst pdata list` and `ccst pdata query` order records oldest first and then apply `--limit`, so a
result that is cut off loses the newest records, and says nothing. A project doc hard-coded a limit
that one group was close to reaching; past it, every new record would have been invisible to those
reads.

Observed in the code (not reproduced by running it):

- `lib/pdata/repository.py`: `list_base_records` and `query_records` both use
  `ORDER BY created_at, id` then `LIMIT ?`.
- `_cmd_pdata_list` and `_cmd_pdata_query` in `cli/ccst.py` print the rows and nothing else.
- `ccst pdata search` without `--sort` also keeps the oldest rows under `--limit`, silently.
- `list` and `query` accept `--limit 0` (no rows) and negative values (SQLite reads them as no
  limit); `search` rejects both.
- Without `--limit` no cap applies, so the fix is visibility and a way to ask for the newest rows.

## What Changes

- `list`, `query` and `search` print a one-line notice on stderr when `--limit` leaves matching
  records out. Stdout and exit code are unchanged.
- `list` and `query` gain `--newest N`: the N most recently created matching records.
- `list` and `query` reject `--limit` and `--newest` values below 1, and reject the two together.
- New `ccst doctor` check: WARN for each Claude instruction file or skill that hard-codes a
  `ccst pdata` read limit that drops the newest records.
- The two shipped skills that tell sessions how to write `ccst pdata` reads say not to put a fixed
  `--limit` on a read that must be complete.

Not included: a "next id" or max-of-field command. Record ids are UUIDs assigned by `pdata add`;
see design.md for project-defined sequence fields.

Version effect: minor.

## Capabilities

### New Capabilities

- `pdata/limit-truncation`: the truncation notice, `--newest` and limit validation.
- `pdata/fixed-limit-check`: the doctor check for hard-coded limits.

### Modified Capabilities

None. `pdata/search` output is unchanged; its notice is specified in `pdata/limit-truncation`.

## Impact

`cli/ccst.py`, `lib/pdata/{repository,service,search}.py`, `lib/doctor.py`, a new small module for
the text scan, two shipped `SKILL.md` files, README, CHANGELOG, tests.
