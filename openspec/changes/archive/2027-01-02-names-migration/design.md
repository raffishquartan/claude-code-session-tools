## Context

`lib/pdata/store.db_path` is the only function that says where a store is. `lib/names_check.py` already lists what the migration meets. `lib/projects.py`
reads the names of projects from the stores too.

## Goals / Non-Goals

**Goals:** no record lost at any interruption; no record that an old program writes disappears without an error; installing alone is safe; one command for the rest.

**Non-Goals:** task lists (next part); records for repos; checks of the versions on other machines: nothing they share changes here.

## Decisions

- **What is left is read from the stores, not from a journal.** A store in the old place waits; a marker there says that it moved. `sessions.db` records only
  that a run ended, failed or was taken back, which decides whether the next run may start by itself.
- **The marker is made before the copy takes its place.** Copy to `projects/.<name>.db.moving`, compare, replace the content of the old file by the marker in one
  transaction, then rename the copy. The other order leaves, after a stop between the two, two stores that both look right and can both grow. In this order there
  is always exactly one store with the records. After a stop in between, `db_path` raises until the next run has renamed the copy.
- **The marker is made inside the old file.** A program that waited for the lock then gets an error. In a replaced file its record would be lost without a word.
- **The marker declares `records.id` as `MOVED TO CCST 7`.** The format check of 4.0.0 and later refuses an unknown type, so old commands, sync and
  `rehydrate --force` stop there. Code without that check meets a trigger that refuses inserts.
- **The gate is in `db_path`**, so every use of a store has it, also one that only asks whether the file exists. Commands ask before, for a better message and for
  the answer about all projects.
- **Two copies are compared by a hash of everything they hold** (schema and rows, texts as bytes). The published dump leaves out triggers and cannot hold a text
  that is not UTF-8.
- **A store of format 3, or one whose change to format 4 was not verified, moves as it is.** The commands that convert it look for it in the new place. Refusing
  would leave a user who jumps from an old release without any command that can help.
- **A run that stopped after its backup is not repeated by itself.** Each try makes a backup, and a job each hour would fill the disk. `ccst upgrade` goes on.
- **Nothing moves while an older `ccst` is on the PATH.** Sessions and jobs would start it and not find the records. It also keeps a development checkout from
  moving the stores of the installed version.
- **The way back starts from the stores as they are now**, not from the backup, so that later records stay. It goes to 6.26.1: older releases do not read the names
  in rewritten files.
- **The texts come last and need a yes.** An older `ccst` takes `project:<name>` for the name of a new project.

## Risks / Trade-offs

- [A large store is locked while it is copied] → writers wait up to their timeout and get an error, not a loss. Readers go on.
- [`rehydrate` of a program that began before the upgrade replaces a store file during its move] → its records are those of the published dump, and doctor reports
  the store in the old place.
- [An older version removes the marker by hand, or a file is put back from a backup] → `db_path` raises and doctor FAILs. The two are never mixed.
- [The backup stays] → it is the user's to remove; the runbook says when.
