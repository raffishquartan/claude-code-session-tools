## Decisions

- **The last machine, not the first.** The question a user asks is where to resume, and a session moved between machines has its newest
  transcript where it last ran.
- **Only a write for something happening now records the machine.** A write with a past time (`move-session` copying a row) carries the
  source row's machine instead.
- **Old and backfilled rows stay unknown.** The database is local, so its rows were probably written here, but a copied or restored
  database makes that a guess. A transcript's folder does not say either.
- **Readers accept a database without the column.** A read-only connection does not add columns, and the first command after an upgrade
  may be a read.
- **The name comes from `machine_identity.resolve()`**, the one already used for `pdata` sync, so one machine has one name. Renaming a
  machine does not rewrite old rows. A host name that changes (some networks rename a laptop) gives several names until the user
  runs `ccst machine-identity confirm`.
- **A damaged identity file must not break a hook.** `resolve()` now runs in the session start and stop hooks, so it falls back to the
  host name for a file it cannot read or decode, as it already did for bad JSON.

## Not changed

- Sessions started without `ccd` or `ccr`: the hooks write no row for them, so neither times nor machine change.
- `move-session` onto a row that already exists for the same transcript: that row's machine is kept.
- Text output of `ccs`. The name stays on this machine: `sessions.db` is never published.
