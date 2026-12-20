## Context

`importlib.metadata.version(<distribution name>)` is the only runtime dependency on the
distribution name besides the PyPI JSON URL used by `ccst doctor` and the text of upgrade hints.

## Decisions

- Rename the distribution only. The import package, console scripts and data locations stay, so no
  data moves and no migration check is needed.
- The version lookup uses the new name only. An installed 5.0.0 always has the new metadata. A source
  checkout without installed metadata keeps its existing fallback.
- `~/.cache/cc-session-tools/` stays: it is a data location, not the distribution name, and moving
  it would add a migration for nothing.
- The pdata UUID migration texts that pin `cc-session-tools==<last format-3 release>` name releases
  that exist only under the old name, so those pinned commands are left unchanged. Every other
  hint, including the `--upgrade` lines in `migrate_uuid.py`, the runbook and its test, names the
  new distribution. The old releases are being removed from PyPI, which leaves the pinned path
  without a source; handled separately (open point for the user).
- Old and new distributions ship the same console scripts, so uv refuses to install the new one
  next to the old one. The upgrade steps are fixed: `uv tool uninstall cc-session-tools`, then
  `uv tool install claude-code-session-tools`, then `ccst install-everything --apply`. The last
  step is needed because the version stamp does not change (5.0.0 is unreleased) and skill
  symlinks point into the tool folder, which is named after the distribution.
  `install-everything.sh` detects an old install and prints these steps instead of failing.
- "cc-session-tools repository" in messages is corrected to `claude-code-session-tools`.
- The maintainer machine's one-time cleanup (uninstall the old tool before `uv tool install
  --reinstall <checkout>`) is added to `.claude/CLAUDE.md`.
- The PyPI side (pending trusted publisher for the new name, the placeholder under the old name)
  is done by the user and Claude outside this change; the tag for 5.0.0 waits for the pending
  publisher.
- A placeholder release under the old name is built outside this repository and is not part of
  this change.

## Risks

- A user running `uv tool upgrade cc-session-tools` stays on the last installed version. Mitigation:
  placeholder release, CHANGELOG upgrade steps, README.
- `check_pypi_version` fails open: an unsynced old install shows "up to date" against the
  placeholder, and a new install queried before the first release shows "PyPI query failed".
  Acceptable.
- A missed `cc-session-tools` string in a hint sends users to a name with only a placeholder.
  Mitigation: a grep task over source, tests, README, scripts and active specs.
