## 1. Behaviour, test first

- [x] 1.1 Scoped keys: build, parse and match (`doctor_mutes.py`, `filter_unmuted_issues`)
- [x] 1.2 Per-project checks carry a scoped key; a mute of the check alone covers them all
- [x] 1.3 `check_commit_hooks` gives muted repositories' problems as separate results; the shared folder is never muted that way
- [x] 1.4 `--repo` and `--project` on `--mute` and `--unmute`, with each refusal
- [x] 1.5 `--list-mutes` prints both kinds in the form `--unmute` takes
- [x] 1.6 Plain doctor leaves out muted problems, counts them, and exits 0 when nothing else is wrong; `--all` marks them
- [x] 1.7 `--drift` and the `pending-migration` hook follow scoped mutes; the install health check still runs

## 2. Documentation and release

- [x] 2.1 README: a section on muting, the command table, the `git:commit-hooks`, `git:hooks-path` and fixed-limit texts
- [x] 2.2 CHANGELOG, version 6.15.0 and `uv.lock`
