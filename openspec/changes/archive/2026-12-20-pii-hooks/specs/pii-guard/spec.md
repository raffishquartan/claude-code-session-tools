## ADDED Requirements

### Requirement: Git hooks check what is committed and pushed
The check SHALL offer `pre-commit`, `commit-msg` and `pre-push` hook modes. `pre-commit` SHALL check
added lines of the staged diff and names of staged added or changed files, not the working tree.
`commit-msg` SHALL check every line of the message file, comment and scissors lines included. Removed
lines and deleted file names SHALL NOT be flagged. The clone's location, the remote URL and git's
temporary files SHALL NOT be scanned.

#### Scenario: Staged content, not the working tree
- **WHEN** a file with an email address is staged and the working tree copy is then cleaned
- **THEN** the pre-commit hook fails

#### Scenario: A commit message
- **WHEN** a commit message contains a real-looking email address
- **THEN** the commit-msg hook fails, reporting the message line

#### Scenario: A message given with -F keeps a scissors line
- **WHEN** `git commit -F` is given a message with a real-looking email below a scissors line
- **THEN** the commit-msg hook fails, because git keeps that line

### Requirement: Pre-push checks everything a push publishes
For every pushed ref, the `pre-push` mode SHALL check each commit not already on the remote (its added
lines against its first parent, its added file names and its message), the local and remote ref
names, and the message of an annotated tag.

#### Scenario: A commit made with hooks skipped
- **WHEN** a commit made with `--no-verify` adds a real-looking detail and is pushed
- **THEN** the pre-push hook fails, naming the commit

#### Scenario: Removing a detail
- **WHEN** a pushed commit only removes a line holding a real-looking detail
- **THEN** the pre-push hook passes

#### Scenario: A private term in a branch or tag
- **WHEN** a pushed branch name, or an annotated tag's message, contains a listed term
- **THEN** the pre-push hook fails without printing the term

#### Scenario: A private term in the clone's location
- **WHEN** the clone's absolute path contains a listed term and the committed content is clean
- **THEN** every hook passes

### Requirement: One command installs hooks that keep the machine's own hooks
`scripts/pii_hooks.py install` SHALL write the three shims into `<git-common-dir>/ccst-hooks` and set
the repository's `core.hooksPath` to that absolute path. Each shim SHALL first run the hook of the same
name that git would run without that setting (global, else system, `core.hooksPath`, else
`<git-common-dir>/hooks`), with the same arguments and standard input, and SHALL fail if it fails. A
checkout without `scripts/check_pii.py` SHALL still run that hook and SHALL say the check was skipped.

#### Scenario: A global hook fails
- **WHEN** a global hooks folder holds a failing pre-commit hook and the hooks are installed
- **THEN** a commit fails even though its content is clean

#### Scenario: Same arguments and input
- **WHEN** a push runs with a global pre-push hook installed
- **THEN** that hook receives the same arguments and standard input git gave the shim

#### Scenario: A branch without the check
- **WHEN** the checked-out branch has no `scripts/check_pii.py`
- **THEN** the global hook still runs and the commit proceeds if it passes

#### Scenario: No global hooks folder
- **WHEN** no global or system `core.hooksPath` is set and `.git/hooks` holds a hook
- **THEN** the shim runs that hook

### Requirement: The hooks can be refused, removed and inspected
The installer SHALL refuse to replace a repository `core.hooksPath` that points elsewhere. `uninstall`
SHALL remove the shims and the settings the installer made. `status` SHALL report the installation
and exit non-zero when it is missing or stale.

#### Scenario: Another hooks path is set
- **WHEN** the repository already sets `core.hooksPath` to another folder
- **THEN** install exits non-zero and changes nothing

#### Scenario: A stale shim
- **WHEN** an installed shim was edited
- **THEN** status names it and exits non-zero

### Requirement: The private list can be made mandatory
In hook mode, when the repository setting `ccst.piiRequireTerms` is true, the check SHALL behave as
with `--require-terms`. The installer SHALL set it when a non-empty private list loads and SHALL leave
it unset otherwise.

#### Scenario: A contributor without a list
- **WHEN** no private list exists and the hooks are installed
- **THEN** a clean commit succeeds

#### Scenario: The maintainer's list goes missing
- **WHEN** the hooks were installed while a list existed and the list is then removed
- **THEN** a commit fails with an error naming the missing list
