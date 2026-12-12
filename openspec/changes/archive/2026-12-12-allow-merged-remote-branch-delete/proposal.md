## Why

Rule 14 of `bash-hard-deny` blocks every remote branch deletion, including the routine cleanup of
a branch whose pull request has merged. A merge workflow that runs
`git push origin --delete <branch>` therefore always ends with a leftover branch and a command for
the user to run by hand.

## What Changes

- Rule 14 allows one exact command shape, `git push <remote> --delete <branch>` (or `-d`, flag
  before or after the remote, optional trailing `2>&1`), when the hook itself verifies on GitHub
  that the branch's pull request is merged into the default branch and no open pull request uses
  the branch.
- Every other remote deletion stays blocked: the `:<branch>` refspec, several refs, any other
  flag, prefix or compound command, the default branch, an open PR from or into the branch, a
  branch that moved after its PR merged, a PR merged into another branch, a fork repository, and
  any failure or timeout of the check.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-remote-branch-delete`: when rule 14 permits deleting a remote branch.

### Modified Capabilities

None. No existing spec states rule 14's behaviour.

## Impact

- `src/hooks/bash_hard_deny.py`, plus a new `src/hooks/merged_branch.py` holding the check.
- The hook gains a dependency on `git` and an authenticated `gh` for this one command shape; it
  makes no subprocess call for any other command.
- `README.md`, `CHANGELOG.md`, version 4.18.0 (additive behaviour).
