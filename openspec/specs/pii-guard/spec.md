# pii-guard Specification

## Purpose
Keep personal details out of a public repository by checking tracked text automatically, while
approved placeholders pass without anyone having to approve them.

## Requirements

### Requirement: General personal-detail patterns are rejected
The check SHALL fail on a tracked file that contains a home-directory path, an email address or a UK
mobile number that is not an approved placeholder, and SHALL report the file, line number and kind.

#### Scenario: A real-looking home path
- **WHEN** a tracked file names a home directory whose user is not a placeholder user
- **THEN** the check exits non-zero and reports that file and line

### Requirement: Approved placeholders pass
The check SHALL accept placeholder users (for example `alice`, `bob`, `example`), reserved example
email domains, forge no-reply addresses and the reserved fictional mobile range, with no approval step.

#### Scenario: Dummy values in documentation
- **WHEN** a file uses `/home/alice`, `someone@example.com` and `07700 900123`
- **THEN** the check passes

### Requirement: Private terms come from outside the repository
The check SHALL also reject any term listed in the file named by `CCST_PII_TERMS_FILE`, defaulting to
`~/.config/ccst/pii-terms`, and SHALL NOT print the matched term. When the default file is absent the
general patterns still run. When `CCST_PII_TERMS_FILE` is set (a leading `~` is expanded) but does not
name a readable file, the check SHALL exit 2.

#### Scenario: No private list, as in CI
- **WHEN** `CCST_PII_TERMS_FILE` is unset and the default file does not exist
- **THEN** only the general patterns are applied

#### Scenario: A configured list that is missing
- **WHEN** `CCST_PII_TERMS_FILE` names a path that is absent or is a directory
- **THEN** the check exits 2 naming the variable

#### Scenario: A listed term appears
- **WHEN** a tracked file contains a listed term, in any letter case
- **THEN** the check fails, reporting the file, line and list entry number but not the term

#### Scenario: An invalid entry
- **WHEN** a list entry is not a valid regular expression
- **THEN** the check exits 2 naming the entry number

### Requirement: A missing private list is visible
The check SHALL report how many private entries it loaded, and with `--require-terms` SHALL exit 2 when
there are none.

#### Scenario: Required list absent
- **WHEN** `--require-terms` is given and no list exists
- **THEN** the check exits 2

### Requirement: Paths are checked and never leak a term
The check SHALL apply private terms to file paths, and SHALL hide a path that matches. It SHALL scan
tracked and untracked unignored files from the repository root as they are in the working tree,
skipping binary files. A symbolic link SHALL NOT be followed; its target path SHALL be checked as
text. A path argument that does not exist or is not a file SHALL exit 2.

#### Scenario: A symbolic link
- **WHEN** a path argument is a symbolic link whose target path names a real-looking home directory
- **THEN** the check fails, reporting the link's symlink target, and does not read the target file

#### Scenario: A mistyped path argument
- **WHEN** a path argument does not exist
- **THEN** the check exits 2 naming it

#### Scenario: A term in a file name
- **WHEN** a file name contains a listed term
- **THEN** the check fails without printing the name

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
