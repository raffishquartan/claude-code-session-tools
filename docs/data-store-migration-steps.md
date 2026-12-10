# Data-store migration steps

> Step-by-step instructions for migrating this machine from the pre-1.0.0 flat-file/JSONL/TOML
> data stores to the SQLite (WAL mode) stores under `~/.local/share/claude/`. Companion to
> `docs/data-store-migration-backups.md` (the post-migration audit checklist) and
> `docs/superpowers/plans/2026-07-13-data-store-uplift-*.md` (the full design/implementation
> record). Written 2026-07-17, revised the same day after an exhaustive cross-phase code review
> and a real-data migration test (both against `f/claude-data-store-uplift`, 80 commits over
> `main`) — every finding from both is folded into the steps below, not left as a separate list.
> Updated 2026-07-24 for the 1.0.0 release: the original 0.19.0 tag shipped this restructure as a
> minor bump with no way to detect an unmigrated upgrade (see `ccst doctor`'s `migration-to-1.0.0:*` checks,
> added in 1.0.0) and two of the four migration scripts weren't part of the installed package at
> all (`scripts/migrate_ccmsg_to_db.py`, `scripts/migrate_fires_jsonl_to_telemetry_db.py` — only
> reachable from a source checkout, not `pip`/`uv tool install`). 0.19.0 was yanked from PyPI;
> 1.0.0 supersedes it and ships all four migrations as `ccst migrate <store>` subcommands.
> Reordered 2026-07-25: Steps 3/4 (dry-run/migrate) previously came *before* Step 5 (reinstall),
> but `ccst migrate <store>` / `ccst sessions migrate` don't exist until 1.0.0 is installed —
> following the old order failed at the dry-run step with `invalid choice: 'migrate'`. Reinstall
> now runs first.

## What's changing on disk

| Subsystem | Old location(s) | New location |
|---|---|---|
| `ccmsg` | `~/.claude/cc-messages/` | `~/.local/share/claude/ccmsg.db` |
| `ccsched` | `~/.claude/cc-scheduler/` (`jobs.toml`, `state.json`, `.cursors/`, `.reconcile.*.ts`) | `~/.local/share/claude/ccsched.db` |
| session tags / doctor-mutes | `~/.cache/claude/session-tags/*.tag`, `~/.claude/cc-doctor-mutes.json` | `~/.local/share/claude/sessions.db` |
| session activity sentinels | `<project-root>/cc-sessions/<basename>/.last-opened`/`.last-active` (one pair per session, scattered across every project) | `~/.local/share/claude/sessions.db` — **mtimes copied in, originals left in place, never deleted** (see Step 4) |
| telemetry | `~/.cache/claude/logs/fires.jsonl` (+ `.1`/`.2`/`.3` rotation) | `~/.local/share/claude/telemetry.db` |
| command cache | `~/.cache/claude/logs/command-cache.db` | `~/.local/share/claude/command-cache.db` (path move only, same SQLite format) |
| claude-flags cache | `~/.cache/cc-session-tools/claude-flags.json` | `~/.local/share/claude/claude-flags.json` (path move + atomic-write fix, still flat JSON) |

Every migration script is **non-destructive by construction**: write the new store → verify
(row-count match + spot-check) → tar.gz-backup the old files to
`~/.local/share/claude/migration-backups/` → only then delete the old files. If verification
fails at any point, the script aborts and the old files are untouched. The one exception is the
activity sentinels row above — those are copied, never deleted, by design (harmless once
`sessions.db` is authoritative), so there's nothing to back up or restore for them.

## Script paths (quick reference)

As of 1.0.0, all four migrations are `ccst migrate <store>` subcommands, installed with the
package — no source checkout required on the machine being migrated:

| Step | What it does | Command |
|---|---|---|
| 2 | standalone pre-migration backup | `bash ~/repos/claude-code-session-tools/scripts/backup_pre_migration.sh` (source checkout only — not packaged, since it's a belt-and-suspenders extra on top of each migration's own backup, not required) |
| 3 | reinstall to get the `ccst migrate`/`ccst sessions` subcommands | `uv tool install --reinstall ~/repos/claude-code-session-tools` |
| 4/5 | migrate `ccmsg` | `ccst migrate ccmsg` |
| 4/5 | migrate `ccsched` | `ccst migrate ccsched` |
| 4/5 | migrate sessions (tags/activity/mutes) | `ccst sessions migrate` |
| 4/5 | migrate telemetry | `ccst migrate telemetry` |
| 4/5 | all four in one go | `ccst migrate all` |

These subcommands only exist once 1.0.0 is installed — on this machine, checked directly, the
previously-installed `ccst 0.18.0` has neither a `migrate` nor a `sessions` noun at all (`ccst
migrate --help` → `invalid choice: 'migrate'`). That's why Step 3 (reinstall) has to happen before
Steps 4/5, not after — running `ccst migrate ...`/`ccst sessions migrate` against the old binary
fails outright, it doesn't silently no-op.

Reinstalling ahead of migrating has one consequence worth knowing about: the new binary's hooks
start writing fresh activity into the new stores immediately, before the old data has been merged
in by the migration scripts. Each migration script's `INSERT OR IGNORE` writes tolerate that gap (a
subsequent `migrate` run merges old data in alongside whatever the new binary already wrote), but
doing Steps 2-6 in one sitting — rather than reinstalling and then leaving the migration for later —
avoids the transient digest/cursor blip described in Step 6. `ccst doctor` will FAIL on
`migration-to-1.0.0:<store>` for anything still unmigrated, so you won't lose track of it either way.

## Step 0 — run everything from a plain terminal, not from inside Claude Code

**Important, found during real-data testing:** the `bash-hard-deny` PreToolUse hook statically
scans any script named on a `python`/`python3` command line, including with `--dry-run`, and
blocks it if the script's source contains a destructive-file-operation token
(`.unlink(`/`shutil.rmtree(`/etc.). Three of the four migration scripts legitimately call these
(on their own already-backed-up-and-verified old files) as their last step, so **every command in
Steps 4 and 5 below will be blocked if you ask a Claude Code session to run them** — the block is a
static source scan, so it fires on the dry-run invocation too, not just the real one — and there is
no bypass env var for this particular check. Run them from a regular terminal window instead. This
also sidesteps Step 0's original close-other-sessions concern for the migration commands
themselves (though you should still close other sessions before migrating — see below).

## Step 1 — stop the clock on the old stores

The four flat-file stores with pre-existing data (`ccmsg`, `ccsched`, sessions, telemetry) are
actively written to by any Claude Code session that's currently open. **Close other Claude Code
sessions/windows before migrating** so nothing writes to a flat file mid-migration (a message sent
or job that fires between the migration script's read and its old-file delete would be silently
lost — the script can't see writes that happen after it already read the source). Keep them closed
through Step 3 (reinstall) as well, not just Steps 4/5 — see the reinstall-ahead-of-migrating note
above; a session left open across the reinstall is exactly what triggers that blip.

## Step 2 — full pre-migration backup (belt-and-suspenders, independent of each script's own backup)

Each migration script takes its own backup before deleting anything (see the table above), but
run the standalone snapshot script first anyway — it captures everything in one place, before any
migration script has touched anything, in case you want to inspect or fully roll back later
without hunting through four separate `migration-backups/*.tar.gz` files:

```sh
bash scripts/backup_pre_migration.sh
```

Writes one timestamped tarball to `~/claude-data-store-migration-backup-<timestamp>.tar.gz`
containing byte-for-byte copies of every old-location file listed in the table above (whichever
of them actually exist on this machine — the activity sentinels are deliberately excluded, per the
table's note). Read-only — touches nothing under `~/.claude/`, `~/.cache/claude/`, or
`~/.local/share/claude/`. Safe to run any number of times.

## Step 3 — reinstall the CLI tools

```sh
uv tool install --reinstall ~/repos/claude-code-session-tools
```

`--reinstall` is required — without it `uv` sees the version number changed but may still skip
rebuilding in some cache states; this repo's own `.claude/CLAUDE.md` calls this out explicitly.
This rebuilds the wheel from `main` and updates all six shims (`ccd`, `ccr`, `ccs`,
`claude-code-usage`, `ccst`, `ccmsg`).

Confirm:

```sh
ccst --version   # should print 1.0.0
ccst doctor      # migration-to-1.0.0:<store> checks should now FAIL for ccmsg/ccsched/sessions/telemetry —
                  # that's expected here, since nothing has been migrated yet; it confirms the new
                  # checks are live. They turn OK after Steps 4/5 and the verify in Step 6.
```

## Step 4 — dry-run every migration script

```sh
ccst migrate all --dry-run
```

(or run each individually: `ccst migrate ccmsg --dry-run`, `ccst migrate ccsched --dry-run`,
`ccst sessions migrate --dry-run`, `ccst migrate telemetry --dry-run`)

Each prints what it would do (row counts, files it would touch) without writing anything —
confirmed by direct testing that every writer path in all four scripts is gated behind the
`--dry-run` check before any database connection is even opened. Read the output — in particular
check the malformed/skipped-row counts the telemetry and ccmsg scripts report; a nonzero count
isn't necessarily a problem (both scripts treat this as observability data, not silently-dropped
content — one real-world example seen during testing: a single 2290-byte run of NUL bytes from a
torn write, correctly skipped and counted) but is worth a glance before proceeding.

## Step 5 — run each migration for real, one at a time

```sh
ccst migrate all
```

(or run each individually, in any order: `ccst migrate ccmsg`, `ccst migrate ccsched`,
`ccst sessions migrate`, `ccst migrate telemetry`)

Order doesn't matter between the four — each is independent, and each script's own dry-run/verify
step is unaffected by whether the others have run yet. (One exception on 3.0.0 or later: the
sessions import needs the 3.0.0 uuid schema, so on a machine whose `sessions.db` predates 3.0.0,
`ccst migrate all` runs `ccst sessions migrate-uuid` first; the standalone `ccst sessions migrate`
refuses until you have run `ccst sessions migrate-uuid --write` yourself.) If any one reports a mismatch and aborts,
**stop and read its stderr output before re-running.**

All four are safely re-runnable. Their verify steps tolerate a destination DB that already holds
data, which is what lets you re-run after an aborted attempt or double-check by running a second
time.

**You do not need an empty telemetry.db, and you should not expect one.** The hooks write to
`telemetry.db` from the first Claude Code session after CCST is installed, so by the time you
run this it will already hold rows. The telemetry migration appends alongside them and says so.
Whether the import has already happened is tracked by a marker inside the database, not by
counting rows — so a second run is refused because the import is recorded as done, and never
because the table happens to be non-empty. There is no `--force` flag; if you find advice
mentioning one, it predates CCST 2.0.0.

One consequence worth knowing: imported rows are older than the rows already in the database but
are inserted after them, so they get higher `id` values. Anything reading telemetry in time order
sorts by `ts` (both `ccst telemetry` and the trim job do). The scheduler's per-session catch-up
cursors are advanced past the imported rows automatically at the end of the migration, so
imported history is never resurfaced as new activity.

Expect the sessions migration to take a few seconds even with a large tag corpus (tens of
thousands of `.tag` files) — this was a real ~30-rows/sec bottleneck found and fixed during
testing (now ~8500+ rows/sec), but if you're running an older checkout that predates that fix, a
large corpus taking several minutes is a known slow-not-hung condition, not a bug.

Command-cache and claude-flags need **no migration script** — they're path moves only, picked up
automatically the first time the new binary runs (Step 3). The old files at their pre-1.0.0
locations are not touched or deleted by anything; delete them yourself once you've confirmed the
new binary is working, if you want to reclaim the space.

## Step 6 — verify

```sh
ccl --order-by active --limit 5  # most-recent-5 sessions, reading sessions.db
                                  # (in list mode --limit works with every --order-by; in a search it requires opened or active)
ccmsg list                       # reads ccmsg.db
ccsched list                     # reads ccsched.db
ccst telemetry query --limit 5   # reads telemetry.db
ccst doctor                      # migration-to-1.0.0:<store> checks should now show OK, not FAIL
```

All four listing commands should return data that looks like your pre-migration history, not
empty results.

If you migrated the four stores one at a time rather than all in one sitting, `ccst doctor` and
`ccst gc report` both degrade cleanly against a mix of migrated/not-yet-migrated stores (WARN, not
crash, for anything not yet migrated) — verified directly. The one thing to know about migrating
incrementally: the scheduled-job catch-up digest can misbehave transiently if `ccsched` and
`telemetry` aren't migrated in the same sitting, since the surfacing cursor lives in one store's
DB and the rows it indexes live in the other's. It self-heals (no crash, no data loss — a stale or
default cursor just means the next digest is unusually large or empty once), but migrating all
four together in one sitting avoids the blip entirely.

## Step 7 — audit and retain backups

Follow `docs/data-store-migration-backups.md`'s checklist. Keep both the standalone Step 2
tarball and each script's own `migration-backups/*.tar.gz` for 30 days, then delete.

## Rollback — unwinding the migration

Only the flat-file *reads* stop once you reinstall 1.0.0 — nothing old is deleted until each
migration script's own verify+backup steps pass, and even then the new `.db` files never
overwrite the old ones in place. So rolling back is: restore the old flat files, then reinstall
the old binary.

**1. Restore the old flat files from the Step 2 tarball** (or, per-store, from
`~/.local/share/claude/migration-backups/*.tar.gz` if you'd rather restore one store at a time):

```sh
mkdir -p /tmp/ccst-restore
tar xzf ~/claude-data-store-migration-backup-<timestamp>.tar.gz -C /tmp/ccst-restore

cp -a /tmp/ccst-restore/ccmsg/cc-messages ~/.claude/
cp -a /tmp/ccst-restore/ccsched/cc-scheduler ~/.claude/
cp -a /tmp/ccst-restore/sessions/session-tags ~/.cache/claude/
[ -e /tmp/ccst-restore/sessions/cc-doctor-mutes.json ] && \
  cp -a /tmp/ccst-restore/sessions/cc-doctor-mutes.json ~/.claude/
cp -a /tmp/ccst-restore/telemetry/fires.jsonl* ~/.cache/claude/logs/
cp -a /tmp/ccst-restore/command-cache/command-cache.db ~/.cache/claude/logs/
mkdir -p ~/.cache/cc-session-tools
cp -a /tmp/ccst-restore/claude-flags/claude-flags.json ~/.cache/cc-session-tools/
```

(`cp -a` rather than `mv`/overwrite-in-place, so if any of these already exist — e.g. you
migrated, used the new tools for a while, then decided to roll back — you keep whatever
accumulated there since migrating rather than silently losing it. Check for conflicts first with
`diff -r` if that matters to you.)

**2. Reinstall the pre-migration binary:**

```sh
cd ~/repos/claude-code-session-tools
git checkout main   # or the pre-migration commit if main has since been fast-forwarded past it
uv tool install --reinstall ~/repos/claude-code-session-tools
ccst --version   # should print 0.18.0 again
```

**3. Optional cleanup** — the new `.db` files are harmless left in place (0.18.0 never reads
`~/.local/share/claude/`), but if you want a clean rollback, delete them yourself from a plain
terminal (not from inside a Claude Code session — this is a plain `rm`, no script involved, but
keep the same discipline): `~/.local/share/claude/{ccmsg,ccsched,sessions,telemetry,command-cache}.db`
and `~/.local/share/claude/claude-flags.json`.

---

## Summary of what testing found and fixed before this doc was finalized (2026-07-17)

- **Stray test-polluted `telemetry.db` at the real path**, cleared. An earlier phase's manual
  smoke test wrote 71 synthetic rows (session ids `test-session-1`/`-2`) to the real
  `~/.local/share/claude/telemetry.db` because it didn't override `CCST_DATA_HOME`. Cleared using
  the telemetry migration script's own documented recovery procedure. If you ever smoke-test
  these tools by hand, always set `CCST_DATA_HOME` to a scratch directory first.
- **`migrate_ccmsg_to_db.py`'s verify step used exact row-count equality**, which broke
  re-runnability (a re-run after success, or after an interrupted delete, would false-abort).
  Fixed to `>=`, matching the other three scripts.
- **`sessions.db` bulk writes were ~30 rows/sec** (a fresh connection + full DDL re-run per tag),
  which would have made a real ~24k-tag migration take ~13 minutes and look hung on a first run.
  Fixed to reuse one connection across the whole migration (~280x faster, ~8500+ rows/sec).
- **`migrate_ccmsg_to_db.py`'s final summary and verify step both used cursor *file* count where
  they meant cursor *row* count** (one file can hold several partition entries) — fixed to report
  and verify the real row count.
- **This doc's own predecessor, `docs/data-store-migration-backups.md`, had a wrong path/claim**
  for the sessions activity sentinels (said `~/.claude/projects/**/`, implied they're backed up
  and deleted) — corrected; see that file's own change note.
- **Real-data test scale exercised, no correctness bugs found**: 34 messages + 9,760 cursor files
  (ccmsg); 37,353 telemetry log lines / 36,887 events + 465 catchup rows spanning May–July 2026
  (telemetry); 9 jobs + 7,595 cursors + 7,599 throttles (ccsched); 4,037+ tags and 20 session
  directories sampled (sessions) — all against read-only copies of this machine's real data, in an
  isolated scratch sandbox, never touching the real paths.

## Ordering bug found and fixed (2026-07-25)

The steps above previously ran dry-run/real-migration (then Steps 3/4) before reinstalling (then
Step 5) — but `ccst migrate <store>`/`ccst sessions migrate` don't exist until 1.0.0 is installed.
Confirmed directly against this machine's pre-upgrade `ccst 0.18.0`: it has neither a `migrate` nor
a `sessions` noun (`ccst migrate --help` → `invalid choice: 'migrate'`). The doc's own "Script
paths" section already said as much ("these subcommands only exist once 1.0.0 is installed") but
the numbered walkthrough hadn't been updated to match. Reinstall now runs as Step 3, before any
dry-run or real migration.
