## Context

`ccl` is a shell function in `shell_install.py` that wraps `ccs`. It injected `--order-by active` only when `--global` was given. `ccs` rejects `--limit` unless `--order-by` is `opened` or `active`, because those orders are pushed into SQL (`ORDER BY ... LIMIT`); `start` and `update` are computed in Python.

## Decisions

- **Defaults are applied by `ccs` only when `ccl` sets `CCS_CCL_DEFAULTS=1`** and only in list mode. Review found that injecting flags from the shell truncated searches, broke `--sort`, and mis-scanned abbreviations; `ccs` knows all of this. Plain `ccs` keeps its behaviour, so scripts are unaffected.
- **Notices go to stderr**, so piping `ccl` stays clean.
- **List-mode `--limit` for `start`/`update`/none is a post-sort slice** of the already-sorted list. These orders already walk the whole set, so no SQL push-down is lost; `opened`/`active` keep their SQL limit. The existing guard stays only for search mode, where results are not DB-indexed.
- **`updated` alias** is normalised right after parsing (`argparse` `type=` normaliser on `--order-by`) so every later comparison sees `update`.
- Rejected: making `ccs` itself default to `active`/10 (breaks scripts); a `ccl --all` escape hatch (`--limit` with a large N already does it).

## Risks

- Anyone relying on a bare `ccl` showing everything now sees 10; the notice says how to change it.
- Installed shells keep the old function until `ccst install-everything` re-syncs the fragment; the auto-sync on the next `ccst` command does that.

## Adversarial review findings

- `ccl --emptiness only` (and `--since`/`--days`) combined with the new default limit: for `opened`/`active` the limit is applied in SQL before those filters, so fewer than 10 rows can appear. This is existing `--limit` behaviour, now reached by default. Accepted and documented in the `--limit` help ("applied before filters"); changing filter order is out of scope.
- `ccl` with a search query inherits the defaults; `opened`/`active` + limit is valid in search, so no error path is introduced.
- `-n` detection: `-n`, `-nN`, `--limit`, `--limit=N` are matched; a combined short flag such as `-gn5` is not a ccs form, so is ignored.
- `ccl --order-by` with a missing value still reaches `ccs`, which reports the argparse error; the wrapper adds no second `--order-by`.
