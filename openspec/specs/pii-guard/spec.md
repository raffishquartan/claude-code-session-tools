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
The check SHALL offer `pre-commit`, `pre-merge-commit`, `commit-msg` and `pre-push` hook modes.
`pre-commit` and `pre-merge-commit` SHALL check added lines and names of staged files, not the
working tree. Diffs SHALL be read as text whatever the gitattributes say, skipping a file whose
added content holds a NUL byte. Removed lines and deleted files SHALL NOT be flagged, and the
clone's location, the remote URL and git's temporary files SHALL NOT be scanned.

#### Scenario: Staged content, not the working tree
- **WHEN** a file with an email address is staged and the working tree copy is then cleaned
- **THEN** the pre-commit hook fails

#### Scenario: A gitattribute marks a text file as binary
- **WHEN** `-diff`, `binary` or a binary diff driver applies to a staged text file holding a
  real-looking email
- **THEN** the pre-commit hook fails, and so does pre-push for such a commit made with hooks skipped

#### Scenario: A private term in the clone's location
- **WHEN** the clone's absolute path contains a listed term and the committed content is clean
- **THEN** every hook passes

### Requirement: The commit-msg hook checks the lines git keeps
`commit-msg` SHALL check the message lines git keeps: when `commit.cleanup` is unset, `default`,
`strip` or `scissors` and the comment character is not `auto`, it SHALL skip comment lines and
everything from the scissors line down; otherwise it SHALL check every line.

#### Scenario: A commit message
- **WHEN** a commit message contains a real-looking email address
- **THEN** the commit-msg hook fails, reporting the message line

#### Scenario: Renaming a file whose name holds a private term
- **WHEN** a file whose name holds a listed term is renamed and the message is written in the editor
- **THEN** the commit-msg hook passes, because the template's comment lines naming the old path are
  skipped

#### Scenario: A message given with -F keeps a scissors line
- **WHEN** `git commit -F` is given a message with a real-looking email below a scissors line
- **THEN** commit-msg skips that line, git keeps it, and the pre-push hook fails on the stored
  message

### Requirement: Pre-push checks everything a push publishes
For every pushed ref, the `pre-push` mode SHALL check each commit not already on the remote (its added
lines against its first parent, its added file names, its message as stored, and its author and
committer), the local and remote ref names, and each annotated tag's message and tagger. When a ref
or tag points at a blob or tree, it SHALL check every file name and text file in it.

#### Scenario: A commit made with hooks skipped
- **WHEN** a commit made with `--no-verify` adds a real-looking detail and is pushed
- **THEN** the pre-push hook fails, naming the commit

#### Scenario: Removing a detail
- **WHEN** a pushed commit only removes a line holding a real-looking detail
- **THEN** the pre-push hook passes

#### Scenario: A private term in a branch or tag
- **WHEN** a pushed branch name, or an annotated tag's message, contains a listed term
- **THEN** the pre-push hook fails without printing the term

#### Scenario: A tag on a blob or tree
- **WHEN** a pushed tag points at a blob, or an annotated tag at a tree, holding a real-looking email
- **THEN** the pre-push hook fails and the tag is not published

### Requirement: Identities are checked against the private list
Author, committer and tagger names and emails SHALL be checked against the private term list only,
and an approved address such as a forge no-reply address SHALL NOT be checked.

#### Scenario: A private term in an author name
- **WHEN** a pushed commit's author name contains a listed term
- **THEN** the pre-push hook fails without printing the term

#### Scenario: A no-reply address holding a term
- **WHEN** the author and committer email is a forge no-reply address that contains a listed term
- **THEN** the pre-push hook passes

### Requirement: One command installs hooks that keep the machine's own hooks
Each shim SHALL first run the hook of the same name that git would run without the repository
`core.hooksPath` (global, else system, `core.hooksPath` with include files followed, else
`<git-common-dir>/hooks`), with the same arguments and standard input, and SHALL fail if it fails.
There SHALL be a shim for every hook git looks up by name except `push-to-checkout` and
`proc-receive`, whose mere presence changes git's behaviour.

#### Scenario: A global hook fails
- **WHEN** a global hooks folder holds a failing pre-commit hook and the hooks are installed
- **THEN** a commit fails even though its content is clean

#### Scenario: Same arguments and input
- **WHEN** a push runs with a global pre-push hook installed
- **THEN** that hook receives the same arguments and standard input git gave the shim

#### Scenario: Other hooks keep running
- **WHEN** `.git/hooks` or the global hooks folder holds `post-checkout`, `post-commit`,
  `prepare-commit-msg`, `post-merge`, `reference-transaction` or `pre-merge-commit`
- **THEN** git still runs it through the shim

#### Scenario: A global hooks path in an included file
- **WHEN** the global config sets `core.hooksPath` only through an `include` file
- **THEN** the shims chain to that folder and status names it

#### Scenario: No global hooks folder
- **WHEN** no global or system `core.hooksPath` is set and `.git/hooks` holds a hook
- **THEN** the shim runs that hook

### Requirement: The hooks live outside the clone and carry their own check
`scripts/pii_hooks.py install` SHALL write the shims into `~/.config/ccst/git-hooks`, copy
`scripts/check_pii.py` beside them, and set the repository's `core.hooksPath` to the literal
`~/.config/ccst/git-hooks`. The `pre-commit`, `pre-merge-commit`, `commit-msg` and `pre-push` shims
SHALL run the check from the checkout, or the installed copy when the checkout has none, and SHALL
fail when neither exists. A failed `git config` write SHALL make install exit non-zero.

#### Scenario: A branch without the check
- **WHEN** the checked-out branch has no `scripts/check_pii.py`
- **THEN** the global hook still runs and the installed copy of the check runs

#### Scenario: The clone is moved
- **WHEN** the hooks are installed and the clone's folder is moved
- **THEN** the hooks still run and status reports them installed

#### Scenario: The repository config cannot be written
- **WHEN** `git config` fails during install
- **THEN** install exits non-zero and does not report success

### Requirement: The hooks can be refused, removed and inspected
The installer SHALL refuse to replace a repository `core.hooksPath` that points elsewhere. `uninstall`
SHALL remove the settings the installer made and leave the shared shim folder for other clones.
`status` SHALL report the installation, exit non-zero when it is missing or stale or the shim folder
does not exist, and warn when the chained folder holds a hook that cannot be chained.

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
