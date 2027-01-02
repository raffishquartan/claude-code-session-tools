## Why

An upgrade from 6.x still asks the user to type what a program knows: lines of the global `CLAUDE.md`, commands of scheduled jobs, a `mv` for a shared task
list, a job to turn off and on again. Approval from the phone has five steps by hand, with a key and a settings file that are easy to get wrong.

## What Changes

- In a terminal, `ccst upgrade` asks about each line of the global `CLAUDE.md`, of the files it imports and of copies, about each job with a bare name whose
  meaning is certain, and whose a shared task list is. It makes each accepted change itself and keeps a copy.
- It turns on again a job that was suspended because the records waited.
- No job has to be paused during the upgrade, so that step is gone from the guide.
- A skill that quotes a marker of a managed block is no longer taken for a copy of the global `CLAUDE.md`. A name that is both a project and a repo is the
  project in a command that takes projects only.
- `ccst gate setup-phone` sets up approval from the phone. `ccst upgrade` offers it as an option, and a no is remembered.
- With `gate-config` on, a session needs a code to run that setup, or `ccst upgrade` in a terminal of its own making.

## Capabilities

### New Capabilities

- `cli/phone-setup`: the setup of approval from the phone.

### Modified Capabilities

- `cli/upgrade`: what is asked and changed, and what is still left.
- `cli/names-rewrite`: names in both roots; which files are copies.
- `hooks/confirm-8digit-gate`: the setup is part of the gate's configuration.

## Impact

- New `lib/phone_setup.py`, `lib/settings_env.py`, `lib/terminal.py`, `lib/job_names.py`; `cli/upgrade.py`, `lib/tasklist.py`, `lib/names_rewrite.py`,
  `lib/instruction_files.py`, `lib/name_texts.py`, `hooks/shell_actions.py`.
- The upgrade guide, the phone guide, README, CHANGELOG, `scripts/rehearse_upgrade.py`.
- `ccst upgrade --dry-run`, `--write-texts` and `ccst names rewrite` still never change the global `CLAUDE.md` or a job.
