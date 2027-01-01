## Why

`ccst doctor --mute NAME` silences a whole check. `git:commit-hooks` reports all repositories in one result, so a user who accepts one
repository's hook has to mute the warning for every repository, and a later gap elsewhere goes unreported. Checks that give one result
per project (`pm:records:<project>` and others) have the opposite problem: they can only be muted project by project.
Mutes also act only on `ccst doctor --drift`; plain `ccst doctor` keeps showing what the user has accepted.

## What Changes

- `--mute CHECK` and `--unmute CHECK` take `--repo NAME|PATH` or `--project NAME` and then act on that repository or project only.
- `--mute CHECK` without either covers every repository and project, also for checks that give one result per project.
- `--list-mutes` shows both kinds, in the form that `--unmute` takes.
- Plain `ccst doctor` leaves out muted problems, says how many it left out, and does not count them in its exit code. `--all` shows them,
  marked `[MUTED]`.

## Capabilities

### New Capabilities

- `cli/doctor-mutes`: muting `ccst doctor` checks everywhere, or for one repository or project.

### Modified Capabilities

- `hooks/git-commit-guard`: `git:commit-hooks` reports a repository muted on its own apart from the others.
- `cli/doctor-output-wrapping`: the header line of a muted result.

## Impact

`doctor.py`, `doctor_mutes.py`, `git_hooks.py`, `cli/ccst.py`, their tests, README, CHANGELOG. The `pending-migration` hook follows the
same rule through the shared filter. No change to the table in `sessions.db`. Minor release (6.15.0).
