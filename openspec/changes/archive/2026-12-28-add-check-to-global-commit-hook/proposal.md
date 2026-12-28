## Why

git runs one file per hook event. Where the user's global hooks folder already has a `pre-commit` hook (a secret scanner, for example),
`ccst` only prints the line that hook needs, and ordinary commits by a session stay unchecked until someone adds it by hand. After an
upgrade that is easy to miss, and no deployment tool can be relied on to own the line. A computer whose global `core.hooksPath` names a
folder that does not exist yet gets no hook at all from `ccst install-everything`.

## What Changes

- `ccst install-everything --apply`, so every upgrade, and `ccst gate install-hooks --apply` add the check to an existing `pre-commit` or
  `pre-merge-commit` shell hook in the global hooks folder. A copy of the hook is kept first.
- `ccst install-everything --apply` creates the global hooks folder, with the commit hooks, when `core.hooksPath` names one that does not exist.
- A hook that cannot be edited safely, one in a repository, and an existing push hook are still only reported, with the lines to add.
- `ccst gate uninstall-hooks --apply` takes the added lines out again.
- The upgrade line, `ccst doctor` and the documentation say this. The rule "`ccst` never edits yours" no longer holds for the global folder.

## Capabilities

### New Capabilities

### Modified Capabilities

- `hooks/git-commit-guard`: existing global commit hooks get the check, and a missing global folder is created.

## Impact

`git_hooks.py`, `ccst.py`, `doctor.py`, their tests, README, CHANGELOG. Minor release (6.14.0): no command, option or file format changes.
`CCST_GIT_HOOKS=0` turns all of it off.
