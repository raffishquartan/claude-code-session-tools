## Why

`ccl` is the quick "what was I doing" listing, but a bare `ccl` prints every session in unspecified order, and only `ccl --global` sorted by activity. Its help also contradicts behaviour: `--order-by update` looks like a normal sort, yet `-n`/`--limit` combined with `update` or `start` is rejected, and the `--order-by` value `updated` (the natural spelling) is not accepted at all.

## What Changes

- `ccl` with no `--order-by` uses `--order-by active` (with or without `--global`) and prints `ccl: --order-by not given, defaulting to --order-by active` to stderr.
- `ccl` with no `-n`/`--limit` uses `--limit 10` and prints `ccl: --limit not given, defaulting to --limit 10 (use --limit N to change)` to stderr.
- `ccs --limit` works in list mode with every `--order-by` value (`start`, `update`, `opened`, `active`) and with no `--order-by`; for `start`/`update` it slices after sorting. In a search (a query is given) it still requires `opened` or `active`, and the error says "in a search".
- `ccs --order-by updated` is accepted as an alias for `update`.
- `ccl --help`, the `ccs` `--limit` help and epilog, and the README describe exactly this.
- Minor version bump 4.12.1 to 4.13.0.

## Capabilities

### New Capabilities
- `cli/ccl-defaults-and-limit`: default ordering and limit of `ccl`, and `--limit`/`--order-by` semantics of `ccs` list mode.

### Modified Capabilities

## Impact

- `src/cc_session_tools/lib/shell_install.py` (the `ccl` fragment), `src/cc_session_tools/cli/ccs.py`, `README.md`.
- `tests/test_ccst_shell_install.py`, `tests/test_ccs_sentinel_sort.py`, a new alias test.
- `pyproject.toml`, `uv.lock`, `CHANGELOG.md`.
- Scripts that call `ccl` and parse stdout are unaffected (notices go to stderr) but now get at most 10 lines unless they pass `--limit`.
