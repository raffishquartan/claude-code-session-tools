## Context

The request: `ccs` cannot find sessions older than the database; consider a backfill from transcripts and a host column. Observed: rows are keyed by `(project_dir, basename, uuid)`; the uuid exists only in the transcript file name; `custom-title` records link a transcript to a folder (the same signal `find_jsonl_for_session` uses).

## Decisions

- **Match by `custom-title` only**, not the `session_tags` table: it is the authoritative link, works for sessions that never had a tag row, and avoids reading the real database during matching.
- **Insert through `ensure_session_row`** (do-nothing on conflict, reconciles an ambiguous-migration row), then set `last_active` from the transcript mtime only when it is still NULL, so a rerun can never overwrite a real timestamp. `last_opened` stays empty: the open time is unknown and an invented one would reorder `--order-by opened`.
- **Report, do not guess, for folders without a transcript** (the transcript may be on another machine; its uuid cannot be invented).
- **No host column.** It needs a schema change, a migration and a `doctor` check, and nothing consumes it yet. Revisit when a consumer exists.
- Dry-run default and `--execute`, matching `ccst repair sessions` and `ccst gc`.
- Transcript directory lookup uses the existing `transcript_dir_for_project` encoder. That encoder replaces only `/` and `.`, so a project path with `_` or other punctuation resolves to the wrong directory and its sessions land under "no transcript"; fixing the encoder is a separate change.

## Adversarial review

- Re-running is idempotent (existing keys are skipped; `last_active` only set when NULL).
- A folder matching transcripts in two projects cannot happen: the transcript directory is derived from the folder's own project path.
- Large trees: one `glob` and one pass over each matching transcript's lines per folder; acceptable for a one-shot command.

## Review round (PR 203)

- A transcript titled with only the tag suffix is matched to a folder only when no other folder in the same project shares that suffix; otherwise only the full basename matches (the 3.0.0 migration also used the exact basename). Shared-suffix folders without a basename-titled transcript are reported under "no transcript".
- A pre-3.0.0 database makes the command exit 1 pointing at `ccst sessions migrate-uuid --write`.
- Project directories are resolved (as the hooks store them), an unreadable `cc-sessions/` directory is skipped and a transcript that vanishes between scan and stat is skipped.
- The report and docstring state that rows are per uuid, so a folder that already has a row gains rows for extra transcripts with its title (forks).
- Declined: reusing `sessions` private helpers and `_now_iso` stays, as they are same-package and the alternative is a second copy of the matching logic.
