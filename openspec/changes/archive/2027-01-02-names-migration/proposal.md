## Why

7.0.0 looks for record stores in a folder for each kind and stores messages with the kind of their recipient. The stores of 6.x are elsewhere: without
this change the records of every project look as if they were gone, and the first `ccst pdata add` begins an empty store that a sync could publish. An
upgrade goes from any 6.x to 7.0.0 in one jump, with sessions, hooks and jobs of the old version still running, and must lose nothing however it ends.

## What Changes

- The stores, messages and mutes of this machine move to the form of 7.0.0, each store under its own lock, after a backup, with every copy compared. The
  first `ccst`, `ccp`, `ccd` or `ccr` after the upgrade does it when nothing is in the way.
- **BREAKING** While a project's records have not moved, commands that need them exit 2 with the reason and `ccst upgrade`. Hooks never move anything.
- A marker stays in the place of each old store, so that an older version gets an error there instead of writing where nobody reads. An older `ccmsg`
  cannot send to a bare name any more.
- `ccst upgrade` (new) does everything in the one safe order, can be run again, and says what is left: records, the names in the user's files as a diff to
  accept or decline, the lines to change by hand, jobs, and a health check.
- `ccst names migrate` and `ccst names rollback` (new), each a dry run without `--write`. The way back keeps everything recorded since.
- `ccst names rewrite --write` refuses while the records wait or while a `ccst` older than 6.24.0 is on the PATH.
- `ccst doctor` FAILs for each store and message that is not in the new form (`migration-to-7.0.0:names`).

## What this part does not do

Task lists of Claude Code get their new names in the next part; `ccst upgrade` has a marked place for that step. Nothing that machines share changes: the
records, their ids, the published dumps and the partitions of messages are as before.

## Capabilities

### New Capabilities

- `pdata/names-migration`: how stores, messages and mutes move, what stops it, what an interrupted run leaves, and the way back.
- `cli/upgrade`: the one command of the upgrade, and what commands and hooks do before it has ended.

### Modified Capabilities

- `cli/names-rewrite`: does not write before the records moved and the installed version reads the new names.
- `cli/names-check`: a store of an old format no longer blocks: it moves as it is.
