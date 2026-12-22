## Why

A user who installed `claude-code-session-tools` with `uv tool install` only learns of a new release
by running `ccst doctor` (check `version:pypi`) or by reading the project page. Releases carry fixes
and migrations, so an out-of-date install quietly misses them.

Observed in the code (not reproduced by running it):

- `lib/doctor.py` `check_pypi_version(installed_version, timeout=3.0)` does the PyPI lookup with
  `httpx.get(https://pypi.org/pypi/<DISTRIBUTION_NAME>/json)`; it is only called from `ccst doctor`.
  It sends httpx's default `User-Agent`, and every failure returns an OK result.
- `cli/ccst.py` `main()` calls `install_sync.ensure_synced(noun, verb, installed_version)` after
  argument parsing, so there is already one place that runs before every ordinary command.
- `lib/install_sync.is_auto_sync_exempt` already names the invocations that must not do side work:
  `hooks run`, `doctor`, `repair`, `migrate`, `sessions`, any `install`/`uninstall` verb.
- Small CLI state lives in `sessions.db` (`install_sync`, `doctor_mutes`), opened through
  `sessions_db.connect`, which sets WAL and the busy timeout.

## What Changes

- Ordinary `ccst` commands print one line on stderr when a newer release than the running version is
  known: the two versions and `uv tool upgrade claude-code-session-tools`.
- The line comes from a cache. The command itself never waits for the network: when the cache is
  more than 24 hours old (or empty), the command starts a detached background process that does the
  PyPI lookup and writes the cache; the next command sees the result.
- On by default. `CCST_NO_UPDATE_CHECK=1` (any non-empty value except `0`) turns it off, including
  the background lookup. No config-file setting (see design.md).
- At most one line per day per release; never for path installs. Silent when: stderr is not a
  terminal, `CI` is set, the invocation is one `is_auto_sync_exempt` names or `update-check`, the
  check is switched off, the lookup fails, or the cache is unreadable.
- The lookup is shared with `ccst doctor`: the HTTP call moves into one function used by both, and
  its request carries the generic `User-Agent` `claude-code-session-tools-update-check`. `packaging` becomes a dependency for version comparison.
- New `ccst update-check status` shows whether the check is on, the cached latest version and when
  it was fetched (the query command the data-store conventions ask for), and `--refresh` forces a
  lookup now.
- The cache is a new `update_check` table in `sessions.db`.

Not included: auto-upgrade; checking pre-releases; any message on stdout; a check in `ccd`, `ccr`,
`ccs`, `ccmsg`, `ccsched` (only `ccst`, see design.md).

Version effect: minor (additive).

## Capabilities

### New Capabilities

- `cli/update-check`: the notice, its cache, the opt-out, the exemptions and the status command.

### Modified Capabilities

None. `ccst doctor`'s `version:pypi` output is unchanged; only the lookup it calls moves.

## Impact

New `lib/update_check.py`; `lib/doctor.py` (calls the shared lookup); `lib/sessions_db.py` (DDL for
the new table); `cli/ccst.py` (one call in `main()`, a `status` subcommand); README (a
`CCST_NO_UPDATE_CHECK` row in the env-var table, a short section); CHANGELOG; tests.
