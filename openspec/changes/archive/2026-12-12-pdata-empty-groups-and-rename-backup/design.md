## Context

`list_record_groups` is also used by `verify`, `search`, `init` classification and
`find_records_by_file_path_prefix`. Record group names cannot contain `_`, so the table name
`ext_<group with _ for ->` maps back to exactly one group.

## Decisions

- **Fix the one source.** `list_record_groups` returns the union of groups with rows and groups
  with an extension table. Empty groups add no rows to the `verify` or search loops.
- **`init` classification keeps its meaning.** It counts only groups with records as existing,
  so empty tables left by a failed `init --write` do not rename a rerun's proposals.
- **`create_backup` takes the files to archive.** By default the whole project folder, as now.
  `rename-group` passes the manifest, when there is one; the database snapshot is always added.
  Archive layout is unchanged, so restoring works the same way.
- **No file in the project folder is touched by rename-group** except the manifest, so nothing
  else needs saving.

## Non-goals

Publishing a rename to other machines: `rename-group` does not advance the vector clock, a
separate fault. The reported hang of `schema list` during a rename: no code path holds a lock during the backup,
and the likely cause (disk load from the compression) goes with the fix. Pruning old backups.
