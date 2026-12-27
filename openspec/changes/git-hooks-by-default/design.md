## Context

`run_install_everything` appends the "Git hooks" step only for `CCST_GIT_HOOKS=1`. `ensure_synced` runs the same steps once per version
and prints only selected lines. `git_hooks.survey` gives the state of each hook file.

## Decisions

- **`0`, `false`, `no` and `off` turn it off.** A switch that stops writes to a user's repositories must not fail towards writing. `1`,
  which 6.11.0 documented, still works; it now also adds the push hook wherever it is missing.
- **Existing hooks stay untouched.** They are often generated or deployed by another tool, which would undo an edit or conflict with it.
  So the gap is reported instead: once after an upgrade, and by `ccst doctor`, which the weekly job runs.
- **The doctor check covers the commit hooks only.** A `pre-push` hook of the user's is common (Git LFS writes one in each repository)
  and the push check does nothing unless the gate covers `publish`. A folder one repository chose is not reported either: it usually
  belongs to a project's own files. The installer still lists both.
- **A missing hook is a WARN only in the shared folder.** A repository made since the last upgrade has none yet, which is normal.
- **The automatic step does less than the command.** It does not create a missing shared folder: that would silence `git:hooks-path`
  while the user's own hooks are still gone. It adds the push hook only where the gate covers `publish`: elsewhere the hook does nothing,
  and Git LFS refuses to add its own beside one. It prints counts, not the lines for each file.
- **A run with a target option of its own skips the step.** Such a run is a trial, and these folders have no target option.
- **No repository root, or one that cannot be read:** the shared folder is still handled. With neither, the command fails as before and
  the install step says why without failing the run.
- **Without ccst a commit goes through.** Refusing every commit on every branch, with the hooks now on by default, costs more than an
  unchecked commit, and the check prevents mistakes only. The push hook still refuses: it backs an approval the user asked for.
  `uninstall-hooks` recognises the earlier text too.
- **The upgrade line can be missed**, for instance when a scheduled job is the first command after an upgrade. So the refusal names both
  ways to turn the check off, and the doctor check stays until an existing hook has the line. No notice is stored.
- **Doctor and the upgrade line count the same hooks:** the user's commit hooks where the check would refuse a commit. A repository
  without a remote or with the opt-out is not counted.

## Risks

- A session's commit on `main` is refused after an upgrade where it was not before. The message names the opt-out for the repository.
- After a downgrade below 6.11.0 the hooks call a command that does not exist, and session commits are refused. The README says to remove
  the hooks first.
- A hook that makes the call through another script is reported as lacking it. The README names `--mute` for that.
- The test suite must never write to a developer's real hooks: it sets `CCST_GIT_HOOKS=0` and an empty global git configuration.
- The survey asks git once per repository, so one command after each upgrade takes a little longer.
