## 1. Shared lookup and cache

- [x] 1.1 Red/green: `fetch_latest_version` (result type, generic User-Agent, plain-version check) and `packaging` comparison in `lib/update_check.py`, replacing `_version_tuple`; `check_pypi_version` uses it with unchanged results
- [x] 1.2 Red/green: `update_check` table in `sessions_db` DDL; read/write helpers; missing table and corrupt file read as empty

## 2. Notice

- [x] 2.1 Red/green: decision function (opt-out, `CI`, non-terminal stderr, `is_auto_sync_exempt`, path installs, parent-side slot claim, once-a-day throttle, newer vs not) with injected clock, cache and spawner
- [x] 2.2 Red/green: detached child (`update_check_refresh`) with watchdog, injected fetch, unreachable-network subprocess test
- [x] 2.3 Red/green: call in `ccst main()` after `ensure_synced`; stdout untouched, exit code unchanged; test that the notice path never calls the real `httpx.get`; `tests/conftest.py` sets `CCST_NO_UPDATE_CHECK=1`

## 3. Status command

- [x] 3.1 Red/green: `ccst update-check status [--refresh]`

## 4. Docs and finish

- [x] 4.1 README (env-var row, short section, status command) and CHANGELOG `[Unreleased]`
- [x] 4.2 Full checks, sync specs, archive, PII check, commit
