## Why

Two faults seen in a project with about 32,000 records and an 18 GB folder, on 4.17.2:

- `ccst pdata schema list` omits a group that has an extension table but no rows, so a caller
  testing whether a group exists concludes it does not. `list_record_groups` reads only the
  `records` table.
- `ccst pdata rename-group` took about five minutes for an empty group. `write()` calls
  `backup.create_backup`, which compresses the whole project folder (a 12 GB archive here),
  although the command changes only the project database and the manifest.

## What Changes

- A group with an extension table is a group: `schema list` shows it with `rows=0`.
- `rename-group --write` backs up what it changes: the database snapshot and the manifest.
  Its help and dry run say so.

## Capabilities

### New Capabilities
- `pdata/empty-groups`: which record groups exist.
- `pdata/rename-group-backup`: what `rename-group` saves before writing.

### Modified Capabilities
- `pdata/search`: the unknown-group error lists every existing group.

## Impact

`lib/pdata/repository.py`, `backup.py`, `rename_group.py`, `search.py`, `cli/ccst.py`, tests,
CHANGELOG, version 4.18.4. `init` and `reorganize` keep the whole-folder backup.
