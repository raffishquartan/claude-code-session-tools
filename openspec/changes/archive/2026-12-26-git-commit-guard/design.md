## Decisions

- **Opt-in.** The hooks go into repositories the user owns and refuse work there, so an upgrade does not add them unasked.
- **Never edit an existing hook.** Git runs one hook file per event. A user's own hook, or one shared folder set by `core.hooksPath`, may
  already be there. The installer prints the line to add and leaves the file alone.
- **Write only to a repository's own `.git/hooks`.** A folder set by `core.hooksPath` may be shared by every repository on the machine,
  be part of a project's files, or be rewritten by a tool. The installer looks there, because that is what git uses, but only prints what
  to add. Setting `core.hooksPath` for the user would turn off every repository's own hooks.
- **The lines for an existing push hook hand its input on.** Git gives the list of refs once; a check that consumed it would leave the
  rest of the hook, such as Git LFS, with nothing to do and no error.
- **One repository cannot fail the others or an upgrade.** Problems are reported per repository, and the `install-everything` step does
  not fail the run.
- **If git does not answer, the commit goes ahead.** The hook prevents mistakes; refusing all work on a slow disk is worse.
- **Only sessions are affected.** The written hook ends at once unless `CLAUDECODE` is set, so commits from the user's terminal cost
  nothing and work without `ccst` on the `PATH`. The lines to paste have the same guard.
- **What passes:** a repository without a remote (local records, test repositories), the first commit of a repository, and a detached
  `HEAD`, which is where a rebase works.
- **Per-repository opt-out:** `git config ccst.allowProtectedCommits true`, for a repository where `main` is the working branch.
- **The branches** are those of `CCST_GATE_PROTECTED_BRANCHES`, shared with the push hook.

## What this does not stop

`--no-verify`, a changed `core.hooksPath`, the opt-out set by the session itself, and a clean `cherry-pick` or `revert`, `rebase`, `am`,
`reset` and a fast-forward, for which git runs no commit hook. It prevents mistakes; it is not a firm control. Branch protection on the server is.
