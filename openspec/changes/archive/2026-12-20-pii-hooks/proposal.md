## Why

`scripts/check_pii.py` only scans the working tree when someone remembers to run it, and CI sees a
change only after it is public. Commit messages, branch names, tag messages and commits made with
hooks skipped are never checked. The rules in `.claude/CLAUDE.md` are one paragraph, so it is easy
to miss what counts as a personal detail.

## What Changes

- `check_pii.py --hook pre-commit|commit-msg|pre-push`: checks staged added lines and staged file
  names; a commit message; or, for each pushed ref, every new commit's added lines, file names and
  message, the ref names and annotated tag messages. Removed lines are never flagged, and the
  location of the clone or of git's temporary files is never scanned.
- `scripts/pii_hooks.py install|uninstall|status`: one command writes three hook shims into
  `<git-common-dir>/ccst-hooks` and points the repository's `core.hooksPath` at that absolute path.
  Each shim first runs the hook of the same name that git would have run without the repository
  setting (the global or system `core.hooksPath`, else `<git-common-dir>/hooks`), with the same
  arguments and standard input, and fails if it fails. A checkout without `scripts/check_pii.py`
  still runs that hook.
- Local setting `ccst.piiRequireTerms`: when true, the hooks fail if the private term list is
  missing. The installer sets it when a list exists; a contributor without a list can still commit.
- `.claude/CLAUDE.md`: the personal-information section becomes a complete rule set.
- `docs/personal-details-guard.md`: setup, a check per step, error-to-fix table; README links it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `pii-guard`: adds git hook checks, the hook installer and the mandatory-list setting.

## Impact

`scripts/check_pii.py`, new `scripts/pii_hooks.py`, `tests/`, `.claude/CLAUDE.md`, README, a new
docs page, CHANGELOG (5.0.0). Nothing in the installed package changes; the hooks are a contributor
tool and are never installed automatically.
