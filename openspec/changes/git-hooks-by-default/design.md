## Context

`run_install_everything` appends the "Git hooks" step only for `CCST_GIT_HOOKS=1`. `ensure_synced` runs the same steps once per version
and prints only selected lines. `git_hooks.survey` gives the state of each hook file.

## Decisions

- **Only the exact value `0` turns it off**, as other ccst switches compare with one exact value. `1`, which 6.11.0 documented, still
  works and is no longer needed.
- **Existing hooks stay untouched.** They are often generated or deployed by another tool, which would undo an edit or conflict with it.
  So the gap is reported instead: once after an upgrade, and by `ccst doctor`, which the weekly job runs.
- **The doctor check covers the commit hooks only.** A `pre-push` hook of the user's is common (Git LFS writes one in each repository)
  and the push check does nothing unless the gate covers `publish`. A folder one repository chose is not reported either: it usually
  belongs to a project's own files. The installer still lists both.
- **A missing hook is a WARN only in the shared folder.** A repository made since the last upgrade has none yet, which is normal.
- **No repository root:** the shared folder is still handled. With neither, the command fails as before and the install step says why
  without failing the run. An unreadable root is reported the same way.
- **The hook text does not change.** `uninstall-hooks` recognises its own files by exact text, so a change would orphan those that 6.11.0
  wrote.

## Risks

- A session's commit on `main` is refused after an upgrade where it was not before. The message names the opt-out for the repository.
- Hooks left behind after ccst is removed refuse every commit by a session. The uninstall instructions put `uninstall-hooks` first.
- The test suite must never write to a developer's real hooks: the suite sets `CCST_GIT_HOOKS=0`, and tests of the step use their own
  repository root and git configuration.
- The survey asks git once per repository, so one command after each upgrade takes a little longer.
