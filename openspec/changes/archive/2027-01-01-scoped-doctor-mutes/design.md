## Context

Mutes are rows `name -> date` in the `doctor_mutes` table of `sessions.db`. `filter_unmuted_issues` drops a WARN or FAIL whose name is in
that set; only `--drift` and the `pending-migration` hook call it.

Checks that report on more than one repository or project:

| Check | Results | Scope |
|---|---|---|
| `git:commit-hooks` | one for all | repository |
| `pdata-fixed-limit` | one per file, named by path | project, for files in a project folder |
| `pdata-init:pending`, `pdata:projects-root`, `pdata-verify`, `pm:records`, `migration-to-<release>:pdata-uuid` | one per project | project |

## Decisions

- **A scoped mute is a row named `<check>@repo:<absolute path>` or `<check>@project:<name>`.** No schema change or migration. An older
  `ccst` finds no check of that name and ignores the row, so a downgrade never turns a scoped mute into a global one. An extra column
  would: old code reads only the name.
- **A result carries its check and its scope** (`CheckResult.check` and `.scope`, empty for most). The filter mutes a result when its name,
  its check, or its check for its scope is muted. Nothing is derived from the text of a name. A `pdata-fixed-limit` result for a file
  outside every project has a check and no scope, so only the bare check or its full name mutes it.
- **`git:commit-hooks` splits only what is muted.** `check_commit_hooks` gets the muted repositories. It judges the others together, as
  now, and adds one result of the same name with a scope for each muted repository that has a problem. `--all` can then show what is muted, and the
  result for the others is OK when nothing else is wrong. One result per repository was rejected: it turns one line into dozens.
- **The shared hooks folder belongs to no repository**, so `--repo` never hides a problem in it, and is refused for a repository that uses it.
- **Hooks that several repositories use are muted when all of them are.** Crediting them to one would hide the problem of the others.
- **A repository is stored by its resolved path.** A name is looked up directly under `CLAUDE_SESSION_TOOLS_REPO_ROOT`; an argument that
  holds a `/` or is exactly `.`, `..` or `~` is a path, so `.github` is a name. Each surveyed hook carries its repository's resolved path,
  and the two are compared as such, also for a repository that is a link. `--mute` refuses a repository that the check does not read, because such a mute would do
  nothing; without a usable repository root it reads none, and the message says so. `--unmute` also accepts one that is gone, by its stored path or its last part.
- **A project exists** when a folder in a projects folder or a pdata database has its name: the checks go by one or the other.
- **`git:hooks-path` takes no option.** It looks at the current repository only, so it lists nothing to choose from. Muting it stays global,
  and the `hooks-path-warning` hook still warns in each affected repository.
- **Checks without a scope refuse the option** and list the ones that take it. A mute that silently does nothing is worse.
- **Plain doctor's exit code ignores muted problems**, as `--drift` does. Otherwise a fully accepted state exits 1 with nothing shown.

## Risks / Trade-offs

- Mutes made for `--drift` start to act in plain doctor at the upgrade → the changelog says so, and each run says how many are left out.
- A mistyped check name is still stored without a complaint → as before; names of results depend on the machine, so there is no full list.
- `--drift` counts stored mutes and plain doctor counts muted problems → each says what it counts.
- A muted FAIL is hidden in plain doctor too → the count line always says how many, and `--all` shows them.
- A moved repository loses its mute, so the warning returns → the safe direction; the old row shows in `--list-mutes`.
- A stored `--mute pm:records`, which had no effect, now mutes all projects → it is what the command said.
