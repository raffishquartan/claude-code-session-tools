## 1. Column

- [x] 1.1 Column, writers and readers in `sessions_db`, with tests: a new and an existing database, a read before the first write, a
  past-time write, a change of machine
- [x] 1.2 `move-session` keeps the source row's machine (test)
- [x] 1.3 The uuid migration rebuilds the table with the column (test)
- [x] 1.4 `machine_identity.resolve()` survives an unreadable or undecodable file (test)

## 2. Output, docs and release

- [x] 2.1 `ccst sessions list` text and `--json` (tests)
- [x] 2.2 README, CHANGELOG, version 6.10.0, `uv lock`
