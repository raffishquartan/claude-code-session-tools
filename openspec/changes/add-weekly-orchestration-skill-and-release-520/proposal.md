## Why

Three things block release 5.2.0:

1. Projects that run a periodic orchestration session (decide and review there, hand reading and
   drafting to agents) each keep a hand-written prompt for it. Requests in ccmsg asked for one
   shared, generic skill that also copes with a skipped week: it must catch up from the previous
   orchestration, not assume seven days, and it must run whatever mirror skills the project has.
   The decision was to ship it here as a `pm-` skill.
2. The pdata migration runbook, the guidance strings in `migrate_uuid.py` and `formats.py`, and the
   runbook test all say `uv tool install cc-session-tools==3.16.2`. That release no longer exists
   on PyPI under that name (the old name is now a stub). Evidence: `git ls-remote --tags origin
   v3.16.2` returns tag `70b7c55e`, and `git show v3.16.2:pyproject.toml` shows the package is
   named `cc-session-tools` version `3.16.2`, so installing from the tag works but the installed
   distribution is named `cc-session-tools` and ships the same commands as
   `claude-code-session-tools`, so the two cannot sit side by side.
   PyPI lists a single release of `cc-session-tools`, a stub (`4.999.999`), so an unpinned install
   silently installs the stub. The tag's `ccst` also runs an install sync before most commands (not
   `--version`, `doctor`, `install-everything`, `hooks run`), so running it unprotected would rewrite
   the real `~/.claude` from its older bundle; `CCST_NO_AUTO_SYNC=1` is its opt-out.
3. The version, lock file and changelog must be prepared for 5.2.0.

## What Changes

- New shipped skill `pm-do-project-weekly-orchestration` (SKILL.md plus references): catch-up since
  the previous orchestration, per-period findings, the project's mirror skills, pdata deadlines due
  in the gap, calendar and ccmsg where available, a numbered decision list, actions by thread within
  a time budget, agent dispatch using the repository's agent-folder convention, one spin-off prompt
  per action with a common block and a ccmsg report-back, and a handover note. Defines the shape
  of the per-project profile and how to ask for a missing one once.
- Marker-phrase test `tests/test_weekly_orchestration_skill.py`; the skill is covered by the
  shipped-skill reference test; README lists it.
- Runbook, guidance strings and test use `uv tool install
  "git+https://github.com/raffishquartan/claude-code-session-tools@v3.16.2"` and add the uninstall
  steps the name clash needs, one shared "Swapping to the 3.x tool" subsection (sessions closed, jobs disabled, tag commit id checked, `CCST_NO_AUTO_SYNC=1` for the whole old-tool window, `ccst doctor` after) and a recovery row (`uv tool uninstall claude-code-session-tools` before,
  `uv tool uninstall cc-session-tools` before the upgrade back). `formats.py` gets one shared
  constant for the command so the three places cannot drift.
- Release prep: `pyproject.toml` 5.2.0, `uv lock`, CHANGELOG `[Unreleased]` becomes
  `## [5.2.0] - 2026-12-21` after checking every chunk's entry, fresh empty `[Unreleased]`, README and
  docs checked for stale statements (the mirror-skills-live-outside wording, and the skill count, which is derived and tested instead of
  hard-coded). CHANGELOG also gains the missing Fixed line for the refusal-before-log-write fix and
  records that `--limit`/`--newest` below 1 now exit 2. No tag.
- Minor version: `--limit 0` was previously accepted but meaningless (it returned nothing and hid the
  records); rejecting invalid input is a fix, not a contract break, so 5.2.0 is a minor bump.

## Capabilities

### New Capabilities

- `skills/pm-do-project-weekly-orchestration`: the orchestration skill.

### Modified Capabilities

- `pdata/uuid-migration`: the way back to 3.x installs from the release tag and handles the name clash.
- `install/distribution-name`: the one allowed use of the old name is now the uninstall of the
  tag-installed old package, not a PyPI install.

## Impact

Skill text, `lib/pdata/formats.py`, `lib/pdata/migrate_uuid.py`, the runbook, tests, README, CHANGELOG,
`pyproject.toml`, `uv.lock`. The config repository later lists the skill as provided by this package
(a ccmsg to it after release). No behaviour of existing commands changes.
