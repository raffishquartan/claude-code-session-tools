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
`~/.config/ccst/pii-terms`, and SHALL NOT print the matched term. When the file is absent the general
patterns still run.

#### Scenario: No private list, as in CI
- **WHEN** the file does not exist
- **THEN** only the general patterns are applied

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
tracked and untracked unignored files from the repository root, skipping binary files.

#### Scenario: A term in a file name
- **WHEN** a file name contains a listed term
- **THEN** the check fails without printing the name
