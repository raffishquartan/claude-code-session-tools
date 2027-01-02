## Why

`ccd` and `ccr` give Claude Code the folder's name as the id of its task list. A project and a repo of the same name therefore share one list, and a folder made
later changes whose tasks a session sees. In 7.0.0 every other name has its kind; the task lists are the last that do not.

## What Changes

- The id of a task list is `project--<name>` or `repo--<name>`, with a short hash at the end when the name has characters other than letters, digits and dashes.
- **BREAKING** An existing list gets its new name at the next `ccd` or `ccr` in its folder, when no session is open there. A copy is kept. An older `ccd`
  does not find it there and begins an empty one.
- A list that two folders used stays as it is, and both go on with it, until the user says whose it is.
- `ccst upgrade` says which lists will move and what the user must decide; `ccst names check` lists the same open decisions.
- `ccst names rollback` gives the lists their old names again.
- The rehearsal of the upgrade covers all of this.

## Capabilities

### New Capabilities

- `cli/task-lists`: which task list a session gets, and how an existing one comes to its new name and back.

### Modified Capabilities

- `cli/upgrade`: a step for the task lists, which comes after the names in the user's files.
- `cli/names-check`: names the task lists that the user must look at.
- `pdata/names-migration`: the way back includes the task lists.
- `install/claude-md-fragment`: where the scope of a task list comes from.
