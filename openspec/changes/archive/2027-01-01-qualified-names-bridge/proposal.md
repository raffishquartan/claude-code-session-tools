## Why

A bare name such as `alpha` does not say whether the folder `alpha` of the projects root or of the repos root is meant, and a folder made later can
change the answer. From 7.0.0 every command will take `project:alpha` or `repo:alpha` only. Before that, every command must understand the new form:
today `ccst pdata add --project project:alpha` makes a store of that name, and the next sync makes a folder of that name.

Two faults exist today without any new form. `ccst pdata add --project <name of a repo>` is accepted: the sync then makes an empty folder in the
projects root, and messages to that name go there and not to the repo. And `ccmsg` accepts a mistyped name with exit 0, though nobody gets the message.

## What Changes

- Every command with a project argument accepts `project:<name>` and `repo:<name>`.
- A bare name keeps its meaning and prints one line on stderr with the qualified command.
- `:` is refused in a project name everywhere, so no store or folder can be called `project:alpha`.
- No store or folder is made for a bare name that is only a repo. Commands on a repo's records say that repos get records in a later release.
- `ccmsg send` refuses a name that is in neither root, stores the folder's exact spelling, and delivers messages that an older version stored as
  `project:alpha`.
- New: `ccst projects list [--json]`.
- JSON output that has a `project` field gets `ref`, `kind` and `name` beside it.
- New doctor check `pdata:store-names` for stores and project folders with `:` in the name.

Nothing that is stored changes its form.

## Capabilities

### New Capabilities

- `cli/qualified-names`: how commands read, check and list the names of projects and repos.

### Modified Capabilities

- `cli/ccmsg-project-path-recipient`: the recipient can be a qualified name; an unknown name is refused.
- `cli/orch-command`: a project argument can be `project:<name>`.

## Impact

`lib/projects.py` (new), `lib/roots.py`, `lib/messaging/`, `lib/pdata/store.py`, `verify.py`, `session_output.py`, `sync_check.py`, `lib/orch.py`,
`lib/orch_run.py`, `lib/doctor.py`, `cli/ccst.py`, `cli/ccmsg.py`, `claude_code_usage/`, tests, README, docs, two skills, CHANGELOG. Minor release (6.24.0).
