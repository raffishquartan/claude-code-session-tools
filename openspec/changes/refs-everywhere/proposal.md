## Why

A name such as `alpha` can be a folder of the projects root or of the repos root, and a folder made later can change which. Release 6.24.0 made every
command understand `project:alpha` and `repo:alpha`; 6.26.0 made every text that CCST prints use them. Inside the code the name is still a `str` whose kind
each function guesses, and stores, messages and limits still hold the bare name, so records for repos cannot be added safely.

## What Changes

- **BREAKING** Every command refuses a name without its kind: exit code 2, nothing read or made, and the whole corrected command on stderr.
- **BREAKING** `ccp` takes whole names only, no first part of a name.
- **BREAKING** Record stores move to `project-db/projects/<name>.db` (`project-db/repos/` for repos, from 7.1.0). Backups move to `pdata-backups/projects/`.
- **BREAKING** Stored recipients and senders of messages, mirror requests, job ids of sync notices and the `project` of JSON output and of manifests hold
  `project:<name>` or `repo:<name>`.
- Every function that is about a project or repo takes a `Ref`, never a `str`, so that the type check finds a caller that forgets the kind.
- The records limit of an unattended run compares the kind too.
- Ids of records, dumps, partitions and scoped mutes do not change: machines with an older release share them.

## What this part does not do

This is the first of four parts that are merged and released together as 7.0.0. **With this part alone, record stores that exist are not found**: they stay
untouched at `project-db/<name>.db`, and commands answer as for a project without records. A bare recipient in the `_global` partition is not delivered, and a
mute of one result by its full name (`pm:records:alpha`) no longer matches. The second part moves and rewrites all of these, and refuses every command while
that is pending. Its places are `repository.connect` and `standard.readonly`, through which the records of a store are read and written. Code that looks first
whether the file of a store exists (`search`, the session index, `verify`, the sync hook) says "no store" before it gets there, so the command line has to
ask too. Without the gate, a first `ccst pdata add` would start an empty store beside the old one. Never release this part alone.
Task lists, the runbook and the rehearsal are parts three and four.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `cli/qualified-names`: a bare name is refused; what is stored holds the kind.
- `cli/ccmsg-project-path-recipient`: recipients and senders are stored with their kind; old bare ones are read in the folder's own partition.
- `cli/orch-command`: whole names only; no prefix.
- `cli/doctor-mutes`, `cli/first-orchestration`, `cli/project-run`, `cli/pm-due`, `pdata/search`, `pdata/record-ids`, `pdata/uuid-migration`,
  `pdata/post-migration-skills`, `pdata/init-pointer-files`, `pdata/projects-root`, `pdata/discoverability`: their commands give names with the kind.

## Impact

`lib/refs.py` (new), `lib/projects.py`, all of `lib/pdata/`, `lib/pm/`, `lib/messaging/`, `lib/orch*.py`, `lib/run_limits.py`, `lib/doctor.py`, `cli/ccst.py`,
`cli/ccmsg.py`, `claude_code_usage/`, the record hooks, tests, README, docs, skills, CHANGELOG. Major release (7.0.0).
