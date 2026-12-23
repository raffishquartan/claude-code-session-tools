## MODIFIED Requirements

### Requirement: Targets must resolve statically and safely
The hook SHALL block a delete target that it cannot resolve statically or that escapes the scratchpad: a target containing a variable, command substitution, arithmetic expansion, brace expansion or a leading `~`; a target whose `..` components or symlinks resolve outside the scratchpad (checked on both the fully resolved path and the resolved parent plus final name); a target whose last component is `.` or `..`; and a glob whose first wildcard component is at or above the scratchpad directory, or that is followed by `..`. A glob whose static prefix is inside or equal to the scratchpad SHALL be allowed only when every current match passes the same checks, and SHALL be blocked when it uses a bracket expression or a wildcard component starting with `.` (whose bash expansion the check cannot reproduce exactly). A `find` with `-mindepth 1` or more MAY use the scratchpad itself as a start path. Because the check runs before the command, the target's parent directory SHALL already exist, a target that does not yet exist SHALL be allowed only for `rm`, `rmdir` or `unlink` without a trailing slash, and the allowance SHALL NOT apply to a command that also runs a link, move or copy command (`ln`, `link`, `mv`, `cp`, `rsync`, `tar`, `unzip`, `ditto`, `install`, `cpio`, `git`) or to an inline script that also creates links or renames paths. `git` SHALL NOT count when its subcommand is `status`, `log`, `diff`, `show`, `rev-parse`, `ls-files`, `blame` or `grep`, its only options before the subcommand are `-C <path>` and `--no-pager`, every argument is literal, and none is an output-file, external-diff or pager option. The words of an allowed literal path SHALL NOT count as an inline script linking, renaming or running a program. The hook SHALL also block `shred` of a file that has other hard links, `rmdir -p`, a relative target of a command run by `find -execdir`/`-okdir`, and an inline-script delete whose literal path is relative.

#### Scenario: Shred through a hard link
- **WHEN** `<scratchpad>/h.txt` is a hard link to a file outside the scratchpad and the command is `shred -u <scratchpad>/h.txt`
- **THEN** the command is blocked

#### Scenario: Symlink created in the same command
- **WHEN** the command is `ln -s /home/alice <scratchpad>/d && rm -rf <scratchpad>/d/notes`
- **THEN** the command is blocked

#### Scenario: Dot-dot escape
- **WHEN** the command is `rm <scratchpad>/../../escape.txt`
- **THEN** the command is blocked

#### Scenario: Symlink escape
- **WHEN** `<scratchpad>/link` is a symlink to a directory outside the scratchpad and the command is `rm -rf <scratchpad>/link/`
- **THEN** the command is blocked

#### Scenario: Variable target
- **WHEN** the command is `rm -rf "$SCRATCH/x"`
- **THEN** the command is blocked

#### Scenario: Glob below the scratchpad
- **WHEN** the command is `rm -rf <scratchpad>/*`
- **THEN** the command is allowed

#### Scenario: Glob at or above the scratchpad
- **WHEN** the command is `rm -rf <session dir>/scr*`
- **THEN** the command is blocked

#### Scenario: Git inspection beside a scratchpad delete
- **WHEN** the command is `git status; rm <scratchpad>/x`
- **THEN** the command is allowed
- **WHEN** the command is `git checkout main; rm <scratchpad>/x`, `git -c core.pager=less log; rm <scratchpad>/x` or `git diff --output=f; rm <scratchpad>/x`
- **THEN** the command is blocked

#### Scenario: Program name inside a scratchpad path
- **WHEN** the command is `python3 -c "import os; os.remove('<scratchpad>/test_popen_x')"`
- **THEN** the command is allowed
- **WHEN** the inline script also calls `os.popen` or `os.rename`
- **THEN** the command is blocked
