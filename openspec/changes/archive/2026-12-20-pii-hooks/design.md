## Context

A machine may set a global `core.hooksPath` (for example a secret scanner). A repository-level
`core.hooksPath` replaces it rather than adding to it, and so does any hook installed only in
`.git/hooks`, which git ignores while any `core.hooksPath` is set. The suggested starting design was:
shims in `<git-common-dir>/ccst-hooks`, `core.hooksPath` set to that absolute path, each shim running
the global hook of the same name first.

## Decisions

- **Shims live outside the working tree**, in `<git-common-dir>/ccst-hooks`, written by the installer.
  A tracked hooks folder with a relative `core.hooksPath` would vanish on any branch or worktree that
  lacks it, and then no hook at all would run, the global one included.
- **The chained hook is resolved when the shim runs, not when it is installed**: `git config --global
  --type=path core.hooksPath`, else `--system`, else `<git-common-dir>/hooks`. This is exactly the hook
  git would run without the repository setting, so a later change to the global setting is followed,
  and a machine with no global setting keeps any hook in `.git/hooks`. (Changed from the suggestion,
  which named only the global hook.)
- **Same arguments and standard input**: the pre-push shim copies standard input to a temporary file
  and feeds it to both the chained hook and the check. The other hooks get no input from git, so the
  shim does not read it (reading would block when a shim is run by hand from a terminal).
- **Recursion guard**: when the resolved chained folder is the shim folder itself (someone pointed
  the global setting at it), the shim does not chain.
- **The checker is found per checkout**: `$(git rev-parse --show-toplevel)/scripts/check_pii.py`. When
  it is absent the shim prints one line to stderr and exits with the chained hook's status.
- **The installer refuses** to replace a repository-level `core.hooksPath` that points elsewhere, and
  names it. Reinstalling over its own shims rewrites them (shims carry a generated-file header).
- **Mandatory list**: local setting `ccst.piiRequireTerms`. The check reads it in hook mode, so the
  shim stays a fixed text. The installer sets it to true when a non-empty list loads; `uninstall`
  unsets it with the hooks.
- **What is scanned**: added lines of the staged diff (pre-commit) or of each new commit against its
  first parent (pre-push), names of added, modified and renamed files (renames are treated as delete
  plus add, so every added file is scanned whole), commit and annotated tag messages, local and remote
  ref names. Removed lines and deleted file names are not. The remote URL, the hook's own path, the
  commit message file's path and git's temporary index path are never scanned, so a private term in
  the clone's location cannot cause a finding.
- **The commit-msg hook scans every line of the message file**, comments and anything below a
  scissors line included. (Changed during implementation: the first version skipped them, and a test
  showed `git commit -F` with `--cleanup=scissors` stores those lines, so skipping them let a detail
  through.) The cost is a false positive when `git commit -v` shows a removed detail in the diff below
  the scissors line, or when the editor template's comments name one; the fix is to commit without
  `-v`. Pre-push scans the stored message in any case.
- **New commits** are `git rev-list <local> --not --remotes=<remote> [<remote sha>]`. Pushing to a
  remote with no tracking refs (a first push, or a URL) scans every reachable commit. That is slow but
  correct: all of it is about to be published.
- **Git options** are pinned on every diff (`--no-color --no-ext-diff --no-textconv --no-renames
  --no-relative --src-prefix --dst-prefix`, `core.quotePath=false`) so user configuration cannot change
  what is parsed.

## Risks / Trade-offs

- Author and committer names and emails are not checked; the hook cannot tell a real identity the
  maintainer chose to publish from a leak. Documented.
- Binary files and binary content are not scanned, as before.
- Hooks can always be bypassed (`--no-verify`, `-c core.hooksPath=`); the rules forbid it and CI still
  runs the general patterns. Hooks are a guard rail, not a control against a determined committer.
- Merge commits are diffed against their first parent, so content merged in from elsewhere is scanned
  again. Correct, occasionally slower.

## Adversarial review of this proposal

- *"Chaining to the global hook makes this repository's commits fail when the global hook is
  broken."* That is the point: the global hook is a control the machine owner chose. The shim adds a
  check, never removes one.
- *"A shim that silently skips when the checker is missing hides a misconfiguration."* It prints a
  line on every run; `status` reports it; CI still runs the check. Blocking would stop all work on old
  branches, which the requirements forbid.
- *"The default term list being optional means hooks pass silently for the maintainer if the list is
  deleted."* The installer sets `ccst.piiRequireTerms` when a list exists, so a later loss blocks.
- *"Resolving the chained hook at run time costs two `git config` calls per hook."* Milliseconds;
  install-time resolution would go stale.
- *"Scanning whole history on a first push will fail on old personal details."* Old details would be
  published by that push, so failing is right; the error table explains rewriting history.
- *"Scanning added lines, not whole staged files, misses a detail already in an unchanged line."* Such
  a line is already committed, the repository check in the test suite and CI scans whole files, and
  flagging unchanged lines would block unrelated commits.
- *"Skipping comment lines in commit-msg matches git."* Only when git opens an editor; a test
  proved `-F` keeps them. Changed to scan every line.
- *"A first push of this repository's own history fails"*: measured on a copy, a full-history
  pre-push scan takes about 13 seconds and does report details in commits that predate the scrub.
  That is the expected result until history is rewritten; normal pushes only scan new commits.
- *"`--remotes=<name>` trusts local tracking refs, which may be stale or forged."* Stale refs only make
  the scan larger. A tracking ref the user moved by hand can hide commits; accepted, documented.
