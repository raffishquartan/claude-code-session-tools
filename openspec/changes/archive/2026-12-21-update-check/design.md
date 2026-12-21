## Decisions

### 1. Never wait for the network: cache plus detached refresh

The notice is read from the cache, so the command's own cost is one readonly SQLite read (the same
order as the install-sync marker read, 0.56 ms in install_sync's measurements). A stale or empty cache starts
`python -m cc_session_tools.lib.update_check` through `subprocess.Popen` with
`start_new_session=True` and stdin/stdout/stderr on `DEVNULL`, then returns at once. The child does
the lookup (timeout 3 s, as doctor) and writes the cache. Alternatives rejected: a 1 s timeout on the
critical path (adds up to a second to every command on a bad network, and to an offline laptop's
DNS); a thread in the command process (a short command exits before the thread ends, so the cache
would rarely fill).

Consequence: the first ever run, and the first run after 24 hours, show no notice; the one after
does. Accepted: the notice is advice, not a gate.

The parent claims the slot before spawning: one conditional write sets `last_attempt_at` only when
it is older than 24 hours, and the child is spawned only by the caller whose write changed the row.
So N simultaneous commands spawn one child, and a child that is killed or hangs cannot cause a
respawn before the day is up. The child has a 10 s hard watchdog (`os._exit`) because httpx's
timeout does not bound name resolution, a 500 ms busy timeout, and tolerates any `sqlite3.Error`.
The parent reaps it from a daemon thread. POSIX only; Windows users run under WSL.

### 2. Which invocations stay silent

- stdout is never written; the line goes to stderr, so pipes and `--json` output are unchanged.
- stderr not a terminal: silent, no lookup. This covers hooks, scheduled `ccsched` jobs and
  redirected logs. `CI` set (non-empty) is also silent, since CI can run under a pty.
- Exempt invocations are `install_sync.is_auto_sync_exempt` (`hooks run`, `install-everything`,
  `doctor`, `repair`, `migrate`, `sessions`, any `install`/`uninstall` verb) plus `update-check`.
  Reusing that function keeps the lists from drifting; it also keeps the child's database write
  away from the commands that rebuild or migrate `sessions.db`.
- `ccst move-session` is dispatched before argument parsing and never reaches the check; `--help`,
  `--version`, bare `ccst` and invalid command lines do not either.
- A path, editable or VCS install (PEP 610 `direct_url.json` present) never gets the line: the
  upgrade command would be wrong for it.
- The line is printed before the command runs (wrapping every `sys.exit` in `main()` to print
  after is not worth it), so for an interactive command it precedes any prompt.
- The line is printed at most once per 24 hours per latest version (`notified_version`,
  `notified_at` in the cache), so a user who does not upgrade is not nagged on every command.

### 3. Opt-out: environment variable only

`CCST_NO_UPDATE_CHECK=1` (any non-empty value other than `0`), mirroring `CCST_NO_AUTO_SYNC`. A config-file
setting is not warranted: ccst has no general user config file today, and adding one for a single
boolean would add a second place to look. A user who wants it off everywhere exports the variable in
their shell profile, which is where `CCST_NO_AUTO_SYNC` and the other `CCST_*` variables already go.
Revisit if a config file arrives for other reasons.

### 4. Cache: `update_check` table in `sessions.db`

Per the data-store conventions (SQLite, WAL, shared connection helper), following `install_sync`:
`update_check(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL, created_at TEXT)`
with keys `latest_version`, `checked_at`, `last_attempt_at`, `notified_version`, `notified_at`. `CREATE TABLE IF NOT EXISTS` in the
`sessions_db` DDL, plus the (it is a new table, so no added-column entry is needed). Additive,
so no migration marker and no major bump. The read path catches `sqlite3.DatabaseError` (no file, no table
yet, corrupt file) and treats it as an empty cache, as `get_synced_version` does.

The cached `latest_version` is compared with the running version on every read, so after the user
upgrades the notice disappears without waiting for the next lookup.

### 5. One lookup, shared with doctor

`fetch_latest_version(timeout) -> LookupResult(version, failure)` lives in `lib/update_check.py`.
`failure` is `"status"` (non-200) or `"error"` (everything else), so `check_pypi_version` maps back
to its two existing skip messages, which stay as they are with their tests. `httpx` is imported
inside the function and called as `httpx.get`, so the existing `patch("httpx.get")` tests still work.
A version is accepted only if it matches `^\d+(\.\d+){1,3}$`, when fetched and again when printed
from the cache, so a hostile body or a tampered database cannot send control sequences to the
terminal. Comparison uses `packaging.version.Version` (new dependency); an unparsable version means
"no notice". `doctor._version_tuple`, which read `5.2.0rc1` as `5.2.0`, is removed and doctor uses
the same comparison.

Request: `User-Agent: claude-code-session-tools-update-check`, plus httpx's standard Accept,
Accept-Encoding and Connection headers; PyPI also sees the IP address and a roughly daily ping from a
ccst install. The README says so next to the opt-out. Proxy variables are honoured. The lookup is
injectable so tests never touch the network, and `tests/conftest.py` sets `CCST_NO_UPDATE_CHECK=1`
for the whole suite so `pytest -s` in a terminal cannot spawn a real lookup.

### 6. Only `ccst`

`ccd`, `ccr`, `ccs`, `ccmsg`, `ccsched` are frequently run, often non-interactively; nagging from them
adds noise for little gain. `ccst` is the command a user runs to maintain the install.

### 7. Status command

`ccst update-check status [--refresh]`: prints enabled/disabled (and why), installed version, cached
latest, last check and last attempt times, the next due time. `--refresh` does a foreground lookup,
writes the cache and reports the result; it ignores the opt-out for that explicit call and says so.

## Review findings not acted on

- Printing after the command instead of before (review item 10): would mean wrapping every
  `sys.exit` in `main()`; accepted and documented as "printed first".
- A Windows branch for process spawning (item 8): not needed, POSIX only (Windows runs under WSL).
