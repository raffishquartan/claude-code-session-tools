## Why

`ccst pdata` finds project folders only under `~/cc` unless `CCST_PROJECTS_ROOT` is set, while `ccst pm`, `ccd` and the session-output
index use `CLAUDE_SESSION_TOOLS_PROJ_ROOT`. Someone whose projects folder is elsewhere, and who followed the README, gets a sync that
publishes to and reads from the wrong folder, hooks that never fire, and a `pdata init` that creates a second project folder under `~/cc`.
The project records guide documents a workaround: set both variables.

Evidence: `store.project_root` and `init_paths.default_projects_root` hold two copies of the rule, neither reading the session root;
`pm/project.py` holds a third that does.

## What Changes

- One function decides the projects folder for `pdata` and `pm`: `CCST_PROJECTS_ROOT`, else `CLAUDE_SESSION_TOOLS_PROJ_ROOT`, else `~/cc`.
- A project that exists only under `~/cc` stays there, so an installation that worked around the old rule keeps its data in place.
- `ccst doctor` reports a project whose `pdata` files are in both folders.
- The guide drops the workaround; the README configuration table names the order.

## Capabilities

### New Capabilities

- `pdata/projects-root`: which folder holds the projects, for every `pdata` and `pm` command and hook.

### Modified Capabilities

- `pdata/readiness-scan`: its project directory follows the same rule.

## Impact

`lib/pdata/store.py`, `lib/pdata/init_paths.py`, `lib/pm/project.py`, `lib/doctor.py`, `cli/ccst.py`, `docs/project-management.md`,
README, the `pdata-sync` hook. Nothing changes for an installation whose projects folder is `~/cc`, or that sets
`CCST_PROJECTS_ROOT`. Minor release (6.6.0). The session-output index keeps its own rule (the session root only).
