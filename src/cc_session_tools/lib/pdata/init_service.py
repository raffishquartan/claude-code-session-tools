"""Orchestration for `ccst pdata init` (spec §7): dry-run classification (steps
0-2) and the write/verify/backup/cutover phase. Every DB write goes through Plan
A's service.py — this module owns no SQL of its own.
"""
from __future__ import annotations

import csv
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cc_session_tools.lib import db
from cc_session_tools.lib.pdata import (
    backup,
    cutover,
    dump,
    formats,
    init_paths,
    manifest,
    rehydrate,
    repository,
    service,
    store,
)
from cc_session_tools.lib.pdata.importers import ImportRow, count_source_rows, import_entry
from cc_session_tools.lib.pdata.manifest import Manifest, ManifestEntry
from cc_session_tools.lib.projects import project_arg


@dataclass
class DryRunResult:
    manifest: Manifest
    report: str
    proposal_path: Path
    # True iff --write would adopt from an existing sync dump rather than classify/import this
    # machine's flat files - see _pending_adoption. When True, `report` already describes the
    # adoption and no proposal file was written; `proposal_path` is still populated (where one
    # *would* go) for callers that print it unconditionally, but shouldn't be treated as pointing
    # at a real file.
    would_adopt_from_dump: bool = False


def dry_run(*, project: str, rehearse: Path | None = None) -> DryRunResult:
    # Checked before resolve_project_root's own mkdir runs - that call (a few lines below) is
    # this project's first-ever root creation for a genuinely new project, so newness can only
    # be detected here, not in write() (which always runs after a dry_run that already created
    # the root days or weeks earlier in the normal CLI flow).
    is_new_project = not init_paths.project_root_exists_already(project, rehearse=rehearse)
    project_root = init_paths.resolve_project_root(project, rehearse=rehearse)
    if is_new_project:
        init_paths.scaffold_new_project(project_root, project)
    proposal_path = init_paths.resolve_proposal_path(project_root)
    with init_paths.project_db_dir_override(rehearse):
        # Checked before anything below opens/creates this project's .db (repository.connect()'s
        # own DDL does that as a side effect - see _already_locally_migrated): a dry run must
        # never create persistent state that could itself go on to poison a later adopt-from-dump
        # decision, which is exactly what happened before this check existed - see that
        # function's docstring for the real incident.
        pending = _pending_adoption(project=project, project_root=project_root)
        if pending is not None:
            latest_path = dump.latest_path(project_root)
            published_at = _format_published_at(pending, latest_path)
            report = (
                f"ccst pdata init --project {project_arg(project)}: a published sync dump already exists "
                f"(from {pending.machine_id}, at {published_at}) and this machine has no local "
                f"pdata content for this project yet.\n\n`--write` will adopt that dump directly "
                f"(same mechanism as the ongoing sync trigger) instead of classifying/importing "
                f"this machine's current flat files, which would create a second, disconnected "
                f"history for this project.\n\nRun `ccst pdata init --project {project_arg(project)} --write` "
                f"to adopt it."
            )
            return DryRunResult(
                manifest=Manifest(project=project, entries=[]),
                report=report,
                proposal_path=proposal_path,
                would_adopt_from_dump=True,
            )

        # repository.connect() runs the base-schema DDL (CREATE TABLE IF NOT
        # EXISTS) on every call — this is what "safe to run against an empty
        # folder... also how a genuinely new project gets its .db" (spec §5) means.
        repository.connect(project).close()
        # The project's already-live record_groups (from a prior ccst pdata init
        # run, from Plan A's service.add_record used directly, or from an
        # unrelated mechanism like Plan C's session-output groups) — threaded
        # through to the classifier so a first-ever/forced-reclassification pass
        # never silently proposes merging a new file into one of them (see
        # classify._disambiguate_record_groups).
        existing_record_groups = frozenset(
            str(group["record_group"]) for group in service.schema_list(project=project)
            # Only groups that have record rows, deleted or not: a failed `init --write` leaves empty extension
            # tables, which must not push a rerun's proposals to other names.
            if group["max_updated_at"] is not None
        )
    m = manifest.load_or_create(
        project_root, project, proposal_path,
        existing_record_groups=existing_record_groups,
    )
    return DryRunResult(manifest=m, report=_render_report(m, project_root), proposal_path=proposal_path)


# A field name proposed by _classify_csv is derived from a real CSV header cell (see
# classify._slugify_field_name) — an ordinary column name slugifies to something short.
# A garbled header (prose/provenance text on the "header" row, spec pdata/
# init-classification-report) instead produces long, many-word sentence-fragment names
# like `pending_owner_s_manual_review`. Neither threshold alone is exact, but a name
# tripping either is worth a reviewer's second look.
_SUSPICIOUS_FIELD_NAME_CHAR_THRESHOLD = 40
_SUSPICIOUS_FIELD_NAME_WORD_THRESHOLD = 5


def _looks_like_garbled_header(field_names: list[str]) -> bool:
    """True when multiple proposed field names read as sentence fragments rather than
    short domain nouns — see spec pdata/init-classification-report. A single long name
    isn't enough on its own (a legitimately verbose but real column header shouldn't be
    flagged); this looks for the pattern repeating across an entry's fields."""
    suspicious = sum(
        1 for name in field_names
        if len(name) > _SUSPICIOUS_FIELD_NAME_CHAR_THRESHOLD
        or name.count("_") + 1 >= _SUSPICIOUS_FIELD_NAME_WORD_THRESHOLD
    )
    return suspicious >= 2


def _render_report(m: Manifest, project_root: Path) -> str:
    if not m.entries:
        return f"ccst pdata init — {m.project}: no files found, empty base schema created."
    lines = [f"ccst pdata init — {m.project}: {len(m.entries)} file(s) classified"]
    for e in m.entries:
        if e.classification == "folder-owned":
            lines.append(f"  [folder-owned] {e.path}")
        else:
            field_names = [f.name for f in e.fields]
            lines.append(
                f"  [db-owned]     {e.path} -> group={e.record_group} "
                f"strategy={e.strategy} fields={field_names}"
            )
            if _looks_like_garbled_header(field_names):
                lines.append(
                    "    ⚠ worth double-checking — these field names read as sentence "
                    "fragments, not column names; this file's header may not be what it "
                    "looks like (see pm-pdata-do-init's garbled-CSV-header caveat)"
                )
    pending = [
        e for e in m.entries if e.classification == "db-owned" and e.migrated_at is None
    ]
    for plan in cutover.plan_pointers(project_root, pending):
        if plan.skipped:
            lines.append(
                f"  ⚠ pointer: {' and '.join(plan.occupied)} already exist(s); the pointer for "
                f"{plan.entry_path} will be skipped (existing files are never overwritten)"
            )
        elif plan.substituted:
            lines.append(
                f"  ⚠ pointer: {', '.join(plan.occupied)} already exists; --write will put the "
                f"pointer for {plan.entry_path} at {plan.pointer_path} instead (the existing file "
                f"is never overwritten; no pointer is written if --leave-no-pointer-files is passed)"
            )
    lines.append(
        "Review/override entries in the proposal file listed below before running --write."
    )
    return "\n".join(lines)


@dataclass
class WriteFailure:
    reasons: list[str]


@dataclass
class WriteResult:
    created_record_ids: list[str]
    entries_written: list[str]
    backup_path: Path | None
    failure: WriteFailure | None
    report: str = ""
    # True when write() adopted an existing sync dump instead of classifying/importing this
    # machine's current flat files (spec "ccst pdata init on a second machine (adopt-from-dump)").
    adopted_from_dump: bool = False


def _validate_no_conflicting_field_types(m: Manifest) -> None:
    """Two manifest entries can legitimately feed the same record_group (nothing
    in this module's manifest/write() design forbids it) — but Plan A's
    schema_add_field/add_extension_column silently no-ops when a field name
    already has a column, so two entries proposing the same field name with a
    *different* sql_type would otherwise have the second entry's type silently
    dropped, with no error, no warning, and no mention in the diff report, and its
    rows coerced/stored under the first entry's column type. Catch the conflict
    here, before any DDL or row import runs (a validation error, exit 2 — not a
    verification failure with partially-inserted rows to roll back), so an
    incompatible pair of entries is rejected up front instead of silently
    corrupting one side's data."""
    seen: dict[tuple[str, str], str] = {}
    for entry in m.entries:
        if entry.classification != "db-owned":
            continue
        for spec in entry.fields:
            key = (entry.db_group(), spec.name)
            prior_type = seen.get(key)
            if prior_type is not None and prior_type != spec.sql_type:
                raise ValueError(
                    f"conflicting sql_type for field {spec.name!r} in record_group "
                    f"{entry.db_group()!r}: {prior_type!r} (from an earlier entry) "
                    f"vs {spec.sql_type!r} (from {entry.path!r}) — align both "
                    f"entries' field sql_type in the proposal before running --write"
                )
            seen[key] = spec.sql_type


def _emit(on_progress: Callable[[str], None] | None, message: str) -> None:
    if on_progress is not None:
        on_progress(message)


def _rollback(*, project: str, created_ids: list[str]) -> list[str]:
    """Soft-delete every id in created_ids (spec §4.5) — no hard delete, full auditability.
    Every id here was inserted earlier in this single-threaded run, so its version is always
    1. Each delete_record call is wrapped individually: service.RecordNotFoundError/
    VersionConflictError are plain Exception subclasses (not ValueError/OSError), so an
    unwrapped raise here would abort the loop mid-way and leave some just-inserted rows
    soft-deleted and others still live. Any rollback failure is returned alongside the
    caller's own failure reasons rather than raised, since the caller still needs a
    WriteResult back, not a crash."""
    rollback_failures: list[str] = []
    for record_id in created_ids:
        try:
            service.delete_record(project=project, record_id=record_id, expected_version=1)
        except (service.RecordNotFoundError, service.VersionConflictError) as exc:
            rollback_failures.append(f"record {record_id}: rollback failed: {exc}")
    return rollback_failures


def _rollback_after_error(
    exc: BaseException, *, project: str, created_ids: list[str],
    on_progress: Callable[[str], None] | None,
) -> None:
    """Roll back `created_ids` after an error `write()` did not anticipate, without ever
    replacing `exc` (the caller re-raises it): a rollback that itself fails is reported through
    `on_progress` and attached to `exc` as a note naming every record id still live, so the
    manual cleanup the failure implies is not a hunt."""
    if not created_ids:
        return
    try:
        failures = _rollback(project=project, created_ids=created_ids)
    except Exception as rollback_exc:
        note = (
            f"rollback of {len(created_ids)} inserted row(s) aborted: {rollback_exc!r} - rows "
            f"from this run may still be live; record ids: {', '.join(created_ids)}"
        )
        exc.add_note(note)
        _emit(on_progress, note)
        return
    rolled_back = len(created_ids) - len(failures)
    _emit(
        on_progress,
        f"Unexpected {type(exc).__name__} - rolled back {rolled_back} of "
        f"{len(created_ids)} inserted row(s)",
    )
    if failures:
        exc.add_note("rows from this run still live:\n" + "\n".join(failures))
        for failure in failures:
            _emit(on_progress, f"  {failure}")


def _recover_from_failed_cutover(
    exc: BaseException, *, project: str, m: Manifest, proposal_path: Path,
    written_entries: list[ManifestEntry], archived: list[ManifestEntry],
    entry_rows: dict[str, list[tuple[str, ImportRow]]],
    on_progress: Callable[[str], None] | None,
) -> None:
    """Cutover failed part-way. An entry whose source was already moved into the archive is cut
    over: its rows are its live copy, so they stay and the entry is marked migrated (a rerun then
    skips it). An entry still in place has its rows rolled back, so a rerun imports it once
    rather than twice."""
    if archived:
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        for entry in archived:
            entry.migrated_at = stamp
        try:
            manifest.save(m, proposal_path)
        except Exception as save_exc:
            exc.add_note(
                f"could not record {len(archived)} already cut-over entr(ies) as migrated in "
                f"{proposal_path}: {save_exc!r}; mark these migrated by hand before re-running: "
                f"{', '.join(e.path for e in archived)}"
            )
    archived_paths = {e.path for e in archived}
    pending_ids = [
        record_id
        for entry in written_entries if entry.path not in archived_paths
        for record_id, _ in entry_rows[entry.path]
    ]
    _rollback_after_error(exc, project=project, created_ids=pending_ids, on_progress=on_progress)


def _check_db_not_locked(project: str) -> None:
    """Pre-flight concurrency guard (raised in an inter-session report,
    gap #2): refuse to start --write if another connection already holds a write
    lock on the project's .db right now — e.g. a concurrent --write, or
    pdata-verify-all's scheduled cadence firing against the same project — rather
    than letting the first schema_add_field/add_record call inside the with-block
    below block on db.py's passive 5s busy_timeout and eventually fail with
    rows already mid-migration. Called as the very first thing inside write()'s
    project_db_dir_override/backup_dir_override with-block so store.db_path()
    resolves the rehearsal-sandboxed path when rehearsing, exactly like every
    other db access in this function.

    No-op if the project has no .db yet (a brand-new project's first --write) —
    nothing to guard, and connecting would create one just to probe it.

    The probe is a throwaway BEGIN IMMEDIATE / ROLLBACK on its own short-lived
    connection, not a lock held across the rest of write() — this does not
    protect against a second --write starting a few seconds *after* this check
    passes (a TOCTOU race that is out of scope; the existing passive
    busy_timeout is still the backstop for that narrower case). Its job is only
    to catch the common case of something *already* actively using the .db,
    immediately and with a clear message, instead of a raw sqlite3 error
    surfacing minutes into the migration.

    busy_timeout is overridden to 0 on this connection only — db.connect()'s
    shared 5000ms default is exactly the passive wait this probe exists to
    avoid; a probe that waits out the same timeout the mutation path already
    relies on would defeat the point of checking up front. isolation_level is
    set to None for the same reason repository.connect() sets it: so this
    caller-issued BEGIN IMMEDIATE isn't wrapped in a second, implicit
    transaction by sqlite3's own legacy transaction handling."""
    db_path = store.db_path(project)
    if not db_path.exists():
        return
    conn = db.connect(db_path)
    conn.isolation_level = None
    try:
        conn.execute("PRAGMA busy_timeout=0")
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError(
                f"cannot start 'ccst pdata init --write' for project {project!r}: "
                f"another process appears to be using {db_path} right now ({exc}) "
                f"— wait for it to finish, or confirm it isn't stuck, then re-run --write"
            ) from exc
        else:
            conn.execute("ROLLBACK")
    finally:
        conn.close()


def _format_published_at(info: dump.DumpInfo, latest_path: Path) -> str:
    """The dump's own embedded dumped_at, not latest_path's filesystem mtime - mtime reflects
    when this machine's copy last changed on disk (local download/OneDrive-sync-settle time for
    a synced file), not when the *source* machine actually published it, which is the whole point
    of showing this to a human at all. Falls back to mtime only if dumped_at is somehow absent
    (a dump written before this field existed) rather than raising over a cosmetic detail."""
    if info.dumped_at is not None:
        return dump.format_dumped_at(info.dumped_at)
    return dump.format_dumped_at(int(latest_path.stat().st_mtime))


def _already_locally_migrated(project: str) -> bool:
    """True iff this machine already has real pdata content for `project` - not merely an empty
    schema-only `.db` file. `repository.connect()`'s own DDL (`CREATE TABLE IF NOT EXISTS`)
    creates that file as a side effect of any read-only operation that opens a connection -
    `dry_run()`'s own schema lookup, `ccst pdata verify`, and others - well before any real
    migration ever happens on this machine. A bare `store.db_path(project).exists()` check
    can't tell that empty file apart from a genuine prior migration, and would misread it as
    "already migrated here" - silently and permanently skipping adopt-from-dump. Confirmed live,
    not hypothetical: a second machine's `ccst pdata init` (no `--write`) created exactly this
    empty file, and the very next `--write` on the same machine then skipped adoption because of
    it, falling through to an ordinary classify/import that failed for unrelated reasons."""
    if not store.db_path(project).exists():
        return False
    conn = repository.connect(project)
    try:
        return repository.has_any_records(conn)
    finally:
        conn.close()


def _pending_adoption(*, project: str, project_root: Path) -> dump.DumpInfo | None:
    """Is there a published dump this machine should adopt instead of classifying/importing its
    own flat files? Returns the validated `DumpInfo` when adoption applies; `None` when there is
    nothing to adopt (no dump has ever been published for this project - the ordinary
    classify/import flow proceeds exactly as before this feature existed) or this machine is
    already genuinely migrated (see `_already_locally_migrated` - ccst pdata rehydrate, not ccst
    pdata init, is the ongoing sync path for that case).

    Shared by `dry_run()` (reports what `--write` would do) and `_adopt_from_dump()` (does it) -
    one check, so the two can never disagree about whether adoption applies.

    Checked via the dump file's own existence, not `DumpInfo.checksum_valid` alone: `read_latest`
    returns `checksum_valid=False` both when no dump was ever published and when one exists but is
    corrupt, and those two cases must not be treated the same - the first is the ordinary
    first-ever migration, the second is a real problem that must be surfaced, never silently
    papered over by falling through to classification.

    A dump of another format than the database `init` creates (format 4) is never adopted:
    neither one in the format 4 location whose header says otherwise, nor a format 3 dump with
    no format 4 dump beside it (another machine has not migrated this project yet)."""
    latest_path = dump.latest_path(project_root)
    if not os.path.exists(latest_path):
        legacy_path = dump.latest_path(
            project_root, pdata_format=formats.PDATA_FORMAT_INTEGER_IDS,
        )
        if os.path.exists(legacy_path) and not _live_already_locally_migrated(project):
            raise ValueError(_format_mismatch_refusal(project, formats.PDATA_FORMAT_INTEGER_IDS))
        return None
    info = dump.read_latest(project_root)
    if not info.checksum_valid:
        raise ValueError(
            f"ccst pdata init --project {project_arg(project)}: the existing sync dump at {latest_path} "
            "failed its checksum check — refusing to silently fall through to a fresh "
            "classification/import, which would create a second, disconnected history for this "
            "project. Publish a fresh dump from a known-good machine (ccst pdata dump --force) "
            "or reconcile manually (ccst pdata resolve) once those commands exist."
        )
    if _live_already_locally_migrated(project):
        return None
    mismatched = dump.mismatched_dump_format(info, local_format=formats.CURRENT_PDATA_FORMAT)
    if mismatched is not None:
        raise ValueError(_format_mismatch_refusal(project, mismatched))
    return info


def _live_already_locally_migrated(project: str) -> bool:
    # The live .db, not a --rehearse sandbox's: a rehearsal copy never contains the real .db, so
    # the sandbox would always look unmigrated and rehearsal would never reach classification.
    with init_paths.live_project_db_dir():
        return _already_locally_migrated(project)


def _format_mismatch_refusal(project: str, dump_format: int) -> str:
    detail = formats.migration_pending_detail(
        project, local_format=formats.CURRENT_PDATA_FORMAT, dump_format=dump_format,
    )
    return (
        f"ccst pdata init --project {project_arg(project)}: refusing to adopt the published sync dump - "
        f"{detail}"
    )


def _adopt_from_dump(
    *, project: str, project_root: Path, on_progress: Callable[[str], None] | None,
) -> WriteResult | None:
    """Spec "ccst pdata init on a second machine (adopt-from-dump)": a project already migrated
    to pdata on another machine publishes a dump into <project_root>/.pdata-db-dump/v4/latest.sql —
    a machine with no local pdata content for this project yet must adopt that dump directly
    (same mechanism as the ongoing rehydrate trigger) rather than classifying/importing this
    machine's current flat files as if this were a first-ever migration, which would produce a DB
    disconnected from the dump's vector-clock history and likely duplicate content already
    captured elsewhere. Returns the early WriteResult to hand straight back from write() when
    adoption ran; None when `_pending_adoption` finds nothing to adopt."""
    info = _pending_adoption(project=project, project_root=project_root)
    if info is None:
        return None
    latest_path = dump.latest_path(project_root)
    published_at = _format_published_at(info, latest_path)
    message = (
        f"Adopting existing pdata from sync dump (published by {info.machine_id}, "
        f"at {published_at}) - skipping file classification/import"
    )
    _emit(on_progress, message)
    # Known limitation, flagged during review rather than silently left undocumented:
    # rehydrate.rehydrate() resolves the dump location via its own store.project_root(project)
    # (env-var based), not the rehearse-aware `project_root` this function was passed via
    # init_paths.resolve_project_root(..., rehearse=rehearse) above. Under --rehearse, these can
    # point at different directories, so the dump actually read here may not be the one this
    # function just checksum-validated. Narrow in practice (--rehearse is an explicit manual
    # opt-in, never an automatic trigger) - not fixed here since it requires making
    # store.project_root() itself rehearse-aware, out of this task's scope.
    result = rehydrate.rehydrate(project, force=True)
    # Checking the outcome matters even though this function already checked checksum_valid
    # itself moments ago: a lock race (DEFERRED) or the dump changing between that check and
    # this call (CHECKSUM_INVALID) are both real, if narrow, possibilities - silently reporting
    # adopted_from_dump=True when nothing was actually rehydrated would be exactly the kind of
    # false success this task exists to prevent.
    if result.outcome is not rehydrate.RehydrateOutcome.FAST_FORWARDED:
        raise ValueError(
            f"ccst pdata init --project {project_arg(project)}: adopting the existing sync dump did not "
            f"complete (rehydrate reported {result.outcome.value!r}, not fast_forwarded) — "
            "no local .db was created. Retry, or reconcile manually (ccst pdata resolve) once "
            "that command exists."
        )
    return WriteResult(
        created_record_ids=[], entries_written=[], backup_path=None, failure=None,
        report=f"ccst pdata init — {project}: {message}.",
        adopted_from_dump=True,
    )


def write(
    *, project: str, rehearse: Path | None = None,
    on_progress: Callable[[str], None] | None = None,
    leave_no_pointer_files: bool = False,
) -> WriteResult:
    project_root = init_paths.resolve_project_root(project, rehearse=rehearse)

    # Both rehearsal-isolation seams are entered for the whole function, not just the
    # write/verify/backup phase below: the adopt-from-dump check must run before the
    # proposal-file requirement (a second machine adopting from a dump has never run dry_run
    # here, so no proposal exists), and its store.db_path()/repository.connect() calls must
    # resolve against the rehearsal-sandboxed .db when rehearsing — project_db_dir_override
    # redirects the .db (Plan A's CCST_PROJECT_DB_DIR seam), backup_dir_override redirects where
    # backup.create_backup() below writes its tar.gz (this module's own CCST_PDATA_BACKUP_DIR
    # seam). Without the second seam, a rehearsed --write would still deposit a real
    # <project>-<YYYYMMDD-HHMMSS>.tar.gz into the production backup directory —
    # indistinguishable by filename from a genuine migration's backup. Both are no-ops when
    # rehearse is None.
    with (
        init_paths.project_db_dir_override(rehearse),
        init_paths.backup_dir_override(rehearse),
    ):
        adopted = _adopt_from_dump(
            project=project, project_root=project_root, on_progress=on_progress,
        )
        if adopted is not None:
            return adopted

        proposal_path = init_paths.resolve_proposal_path(project_root)
        if not proposal_path.exists():
            raise FileNotFoundError(
                f"no classification proposal found at {proposal_path} — run "
                f"'ccst pdata init --project {project_arg(project)}' (add --rehearse if rehearsing) first"
            )
        m = manifest.load(proposal_path)
        _validate_no_conflicting_field_types(m)

        created_ids: list[str] = []
        reasons: list[str] = []
        written_entries: list[ManifestEntry] = []
        # (record_id, ImportRow) pairs per entry — kept (not just the id) so _verify can
        # spot-check DB content against what was actually imported, and so the
        # human-readable diff report (spec §7.1 step 4) has real content to show.
        entry_rows: dict[str, list[tuple[str, ImportRow]]] = {}

        _check_db_not_locked(project)

        db_owned = [e for e in m.entries if e.classification == "db-owned"]
        already_migrated = [e for e in db_owned if e.migrated_at is not None]
        to_import = [e for e in db_owned if e.migrated_at is None]
        # Everything from the first insert through the backup either returns a WriteResult
        # (rolling back by hand) or, for any exception this code did not anticipate, rolls the
        # inserted rows back here before re-raising - never leaves them live with the manifest
        # unmarked and cutover unrun.
        try:
            _emit(on_progress, f"Importing {len(to_import)} file(s)...")
            if already_migrated:
                _emit(
                    on_progress,
                    f"  skipping {len(already_migrated)} already-migrated file(s): "
                    f"{', '.join(e.path for e in already_migrated)}",
                )
            for entry in to_import:
                try:
                    source_path = project_root / entry.path
                    if not source_path.exists():
                        # entry.migrated_at is None here (to_import excludes already-migrated
                        # entries above), so this is not the ordinary "already cut over by an
                        # earlier --write" case — the source is genuinely missing for an entry
                        # this run believes still needs importing. Fail with a specific,
                        # actionable message (still caught by this loop's own except clause
                        # below, so it contributes to `reasons`/rollback exactly like any other
                        # per-entry import failure) instead of a bare FileNotFoundError only
                        # discoverable via the rollback reasons list.
                        raise ValueError(
                            f"{entry.path}: marked db-owned with no migrated_at, but its source "
                            f"file does not exist at {source_path} — if this entry was already "
                            f"migrated by another means, set its classification to folder-owned "
                            f"(or otherwise correct the manifest) before running --write again"
                        )
                    _emit(on_progress, f"  importing {entry.path} -> group={entry.db_group()}...")
                    for spec in entry.fields:
                        service.schema_add_field(
                            project=project, record_group=entry.db_group(),
                            field_name=spec.name, sql_type=spec.sql_type,
                            description=spec.description, default=spec.default,
                        )
                    rows_for_entry: list[tuple[str, ImportRow]] = []
                    for row in import_entry(project_root, entry):
                        record = service.add_record(
                            project=project, record_group=entry.db_group(),
                            content=row.content, file_path=row.file_path,
                            fields=row.fields, created_at=row.created_at, check_standard=False,
                        )
                        created_ids.append(record.id)
                        rows_for_entry.append((record.id, row))
                    entry_rows[entry.path] = rows_for_entry
                    _emit(on_progress, f"    {len(rows_for_entry)} row(s) imported")
                    written_entries.append(entry)
                except (ValueError, OSError, csv.Error) as exc:
                    reasons.append(f"{entry.path}: {exc}")

            _emit(on_progress, "Verifying imported rows...")
            reasons.extend(
                _verify(project=project, project_root=project_root,
                        written_entries=written_entries, entry_rows=entry_rows)
            )

            if reasons:
                _emit(on_progress, "Verification failed — rolling back inserted rows...")
                return WriteResult(
                    created_record_ids=[], entries_written=[], backup_path=None,
                    failure=WriteFailure(
                        reasons=reasons + _rollback(project=project, created_ids=created_ids)
                    ),
                )

            # Still inside both overrides: a rehearsed run's backup must land in the
            # rehearsal sandbox (backup_dir_override), never in the real backup dir.
            _emit(on_progress, "Backing up project and database before cutover...")
            try:
                backup_path = backup.create_backup(
                    project=project, project_root=project_root, on_progress=on_progress,
                )
                _emit(on_progress, f"Backup written: {backup_path}")
            except backup.BackupError as exc:
                _emit(on_progress, "Backup failed — rolling back inserted rows...")
                return WriteResult(
                    created_record_ids=[], entries_written=[], backup_path=None,
                    failure=WriteFailure(
                        reasons=[str(exc)] + _rollback(project=project, created_ids=created_ids)
                    ),
                )
        except BaseException as exc:
            _rollback_after_error(
                exc, project=project, created_ids=created_ids, on_progress=on_progress,
            )
            raise

        _emit(on_progress, f"Cutting over {len(written_entries)} file(s)...")
        archived: list[ManifestEntry] = []
        pointer_notes: list[cutover.PointerPlan] = []

        def _announce_pointer(plan: cutover.PointerPlan) -> None:
            pointer_notes.append(plan)
            _emit(on_progress, _pointer_note(plan))

        try:
            cutover.archive_entries(
                project_root=project_root, entries=written_entries, project=project,
                write_pointer_files=not leave_no_pointer_files, on_archived=archived.append,
                on_pointer=_announce_pointer,
            )
            # Mark every entry this run actually cut over as migrated, and persist that back to
            # the manifest — write() only ever `manifest.load`s otherwise, so without this a
            # later --write would re-attempt (and, pre-fix, roll back) these same now-archived
            # entries. written_entries holds the same ManifestEntry objects m.entries does (see
            # the `to_import`/`written_entries.append(entry)` loop above), so mutating here
            # mutates m.
            migrated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            for entry in written_entries:
                entry.migrated_at = migrated_at
            manifest.save(m, proposal_path)
        except BaseException as exc:
            _recover_from_failed_cutover(
                exc, project=project, m=m, proposal_path=proposal_path,
                written_entries=written_entries, archived=archived, entry_rows=entry_rows,
                on_progress=on_progress,
            )
            raise
        return WriteResult(
            created_record_ids=created_ids,
            entries_written=[e.path for e in written_entries],
            backup_path=backup_path, failure=None,
            report=_render_diff_report(
                written_entries=written_entries, entry_rows=entry_rows,
                pointer_notes=pointer_notes,
            ),
        )


def _verify(
    *, project: str, project_root: Path, written_entries: list[ManifestEntry],
    entry_rows: dict[str, list[tuple[str, ImportRow]]],
) -> list[str]:
    """Spec §7.1 step 4: entry-count parity (DB rows vs. an independent re-count of
    the source file), a content spot-check (DB content vs. what was actually passed
    to add_record), and file_path resolution — all three must hold for every
    newly-inserted row before backup/cutover proceeds."""
    reasons: list[str] = []
    for entry in written_entries:
        rows = entry_rows[entry.path]
        try:
            expected_count = count_source_rows(project_root, entry)
        except (ValueError, OSError, csv.Error) as exc:
            reasons.append(
                f"{entry.path}: could not re-count the source rows for the parity check: {exc}"
            )
        else:
            if len(rows) != expected_count:
                reasons.append(
                    f"{entry.path}: imported {len(rows)} row(s) but re-counting the source "
                    f"gives {expected_count} — entry-count parity check failed"
                )
        for record_id, import_row in rows:
            record = service.get_record(project=project, record_id=record_id)
            assert record is not None, (
                f"record {record_id} inserted this run but missing during verification"
            )
            if record.content != import_row.content:
                reasons.append(
                    f"{entry.path}: record {record_id} content does not match what "
                    f"was imported — content spot-check failed"
                )
            if record.file_path:
                target = project_root / record.file_path
                try:
                    resolves = target.exists()
                except OSError as exc:
                    # A string the OS rejects outright (e.g. "File name too long") raises
                    # instead of returning False; it is the same "does not resolve" outcome.
                    reasons.append(
                        f"{entry.path}: record {record_id} file_path "
                        f"{record.file_path!r} cannot be checked under {project_root}: {exc}"
                    )
                    continue
                if not resolves:
                    reasons.append(
                        f"{entry.path}: record {record_id} file_path "
                        f"{record.file_path!r} does not resolve under {project_root}"
                    )
    return reasons


def _pointer_note(plan: cutover.PointerPlan) -> str:
    if plan.skipped:
        return (
            f"WARNING: no pointer written for {plan.entry_path}: {' and '.join(plan.occupied)} "
            f"already exist(s) and were left untouched"
        )
    return (
        f"Pointer for {plan.entry_path} written to {plan.pointer_path}: "
        f"{', '.join(plan.occupied)} already exists and was left untouched"
    )


def _render_diff_report(
    *, written_entries: list[ManifestEntry],
    entry_rows: dict[str, list[tuple[str, ImportRow]]],
    pointer_notes: list[cutover.PointerPlan],
) -> str:
    """Spec §7.1 step 4's human-readable diff report — old content vs. what landed
    in the DB — for review. Printed by the CLI as part of a successful `--write`'s
    output, immediately after verification passed and before the process would
    otherwise exit; there is no separate interactive confirmation gate ahead of
    backup/cutover (`--write` stays a single atomic operation), so this report is
    the review artifact for that already-completed run, not a pre-cutover prompt —
    the human review gate the spec protects against a wrong classification lives at
    step 2 (proposal review) and step 0 (--rehearse), both of which run before
    --write is ever invoked."""
    lines = ["ccst pdata init --write — verification diff report:"]
    for entry in written_entries:
        rows = entry_rows[entry.path]
        lines.append(f"  {entry.path}: {len(rows)} row(s) -> group={entry.db_group()}")
        for record_id, row in rows[:3]:
            preview = row.content[:80].replace("\n", " ")
            lines.append(f"    id={record_id} content={preview!r}")
        if len(rows) > 3:
            lines.append(f"    ... and {len(rows) - 3} more row(s)")
    if pointer_notes:
        lines.append("Pointer files (existing files were left untouched):")
        lines.extend(f"  {_pointer_note(plan)}" for plan in pointer_notes)
    return "\n".join(lines)
