## Context

`check_commit_hooks` returns at the first problem, and looks for missing files in the shared folder only.

## Decisions

- **One rule for which hooks count.** `git_hooks.unguarded` already leaves out folders one repository chose, repositories without a remote
  and those with `ccst.allowProtectedCommits`. A new `git_hooks.missing` uses the same rule, so both lists agree.
- **A new repository WARNs until the next install or upgrade.** Until now that was left out on purpose. The same silence hid computers where
  no hook was ever added, and sessions really can commit on `main` there meanwhile.
- **At most three files are named per list,** with the number of all, as before.

- **A repository git cannot read** does not WARN, since the check may not act there. The OK text says how many there are.

## Risks / Trade-offs

- A hooks folder that cannot be written keeps the warning → the command it names reports which file failed and why.
- A `.git/hooks` that links out of the repository counts as a folder the repository chose and is not looked at, as in the installer.
- More warnings for users who often clone repositories → one command clears them, and `CCST_GIT_HOOKS=0` or `--mute` turns them off.
