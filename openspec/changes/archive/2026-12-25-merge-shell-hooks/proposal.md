# merge-shell-hooks

## Why

Two hooks judged every shell command: the hard-deny rules and a model review. They ran in
parallel, so the model was paid for commands the rules refused, and the review could only print.

## What Changes

- One hook, `bash-hard-deny`: the rules first, then the review of what they allow.
- With `CCST_REVIEW_BLOCK=1` a `dangerous` verdict blocks the command unless an 8-digit code
  approves that exact command. Off by default.
- `bash-security-review` is no longer a hook. `ccst hooks install` removes its entry and raises the
  merged hook's timeout to 45 seconds on existing installs.

## Impact

- `bash_hard_deny.py`, `bash_security_review.py`, `hook_registry.py`, `hooks-bundle.json`,
  `hooks_install.py`, `ccst.py`, README, CHANGELOG, version.
