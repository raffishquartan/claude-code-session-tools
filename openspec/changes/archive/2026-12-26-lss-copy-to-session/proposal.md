# Proposal

## Why

`>lss` gives Claude the path of the newest screenshot, but the file stays in the screenshot folder,
which people clear out. Later, a session that discussed a screenshot refers to a file that is gone.
Keeping a copy with the session's other working files prevents that.

## What Changes

- In a `ccd`/`ccr` session, each `>lss` that resolves a screenshot also copies it to the session's
  `working/` folder as `lss-<original file name>`, whatever the screenshot's age, keeping its
  modification time.
- The copy never overwrites: an identical copy is reused, and a different file with that name is
  kept while the new copy gets a numeric suffix (`lss-shot-2.png`).
- The injected note still gives the original path and now also names the copy.
- A failed copy is reported on stderr and in the note. The prompt always goes through.
- Outside a `ccd`/`ccr` session nothing is copied and the output is unchanged.
- A screenshot folder that exists but cannot be read is reported instead of failing the hook.
- No new setting and no change to hook registration.

### Evidence and privacy

- Nothing in this package git-ignores `cc-sessions/`. In a repository that does not ignore it, a copy
  is an untracked file, so `git add -A` or `git add .` stages it, and a push publishes it.
  Screenshots can hold private information, so the README says this and says how to ignore the folder.
  The package does not edit the user's ignore files. The same exposure already applies to everything
  else in `cc-sessions/`.
- The hook cannot tell a request from a discussion of `>lss`, so a discussion also makes a copy.

## Capabilities

### New Capabilities
- `hooks/last-screenshot`: resolving the newest screenshot for the `>lss` token, telling Claude where
  it is, and keeping a copy with the session.

### Modified Capabilities

None. The hook had no spec, so this one also records the existing behaviour the copy depends on.

## Impact

- `src/hooks/last_screenshot.py`, `tests/test_last_screenshot.py`, the hook's description in
  `src/cc_session_tools/lib/hook_registry.py`, README.
- Minor version bump to 6.6.0: CHANGELOG, `pyproject.toml`, `uv.lock`.
