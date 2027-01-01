## Why

`bash-hard-deny` allows the removal of a merged branch only as `git push <remote> --delete <branch>`, alone or after one
`cd <absolute path> &&`. A session that works in several checkouts writes `git -C <absolute path> push ...` instead. That
is refused before the merged check runs, so the user has to remove the branch by hand.

## What Changes

- The verified shape may also be written `git -C <absolute path> push <remote> --delete <branch>`. The path follows the
  rules of the `cd` form, and the merged check runs in it.
- Every other git option before `push`, a second `-C`, and `-C` together with a leading `cd` stay refused without a query.

## Capabilities

### Modified Capabilities

- `hooks/bash-hard-deny-remote-branch-delete`: the verified removal may name its repository with `git -C`.

## Impact

`src/hooks/merged_branch.py`, the message in `src/hooks/bash_hard_deny.py`, README, CHANGELOG. Version 6.23.1.
