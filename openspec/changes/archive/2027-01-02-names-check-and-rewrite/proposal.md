## Why

7.0.0 will refuse a name without its kind (`alpha`) and move each record store to a folder per kind. Both need preparation that only the user's machine
can show: instruction files and scheduled jobs that still give bare names, and stores that could not be moved. Today nothing finds either, and CCST
itself still prints bare names in its hooks, doctor, errors, bundled skills and docs, so sessions keep copying the form that will fail.

## What Changes

- New `ccst names rewrite`: shows a diff that puts `project:` or `repo:` before bare names in CCST commands in the user's instruction files. `--write`
  changes the files and keeps copies, `--undo <time>` puts them back. What it does not change it lists with file, line and reason.
- New `ccst names check`: read-only list of what stands in the way of 7.0.0 and of what the migration will change. Exit 1 when something stands in the way.
- New doctor checks `names:stale-texts`, `names:no-folder` and `names:case`, from the same code as `names check`.
- Every command that CCST prints or ships uses a qualified name.

Bare names keep working. Nothing that is stored changes.

## Capabilities

### New Capabilities

- `cli/names-rewrite`: how bare names in instruction files are found, changed and restored.
- `cli/names-check`: what is checked before 7.0.0, and the doctor checks that share it.

### Modified Capabilities

- `cli/qualified-names`: commands in CCST's own texts use qualified names.

## Impact

New `lib/name_texts.py` (finds names in text), `lib/instruction_files.py` (which files), `lib/names_rewrite.py`, `lib/names_check.py`,
`lib/safe_write.py` (taken out of `lib/global_ignore.py`). `lib/db.py`, `lib/projects.py`, `lib/doctor.py`, `lib/install_sync.py`, `cli/ccst.py`, each
module that prints a command, bundled skills and `CLAUDE.md` sections, README, docs, CHANGELOG. Minor release (6.26.0).

Not in this change: `names migrate` and `names rollback` (7.0.0), any record of the versions on other machines.
