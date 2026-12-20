## ADDED Requirements

### Requirement: The verified removal may follow one cd into the repository
`bash-hard-deny` SHALL allow the verified shape when it is prefixed by exactly one
`cd <path> &&`, where `<path>` is absolute, literal and free of `..` components, and SHALL run
the merged-branch check in that directory.

#### Scenario: cd into the repository
- **WHEN** the verified shape follows `cd /example/repo &&` and the branch of that repository
  passes the merged check
- **THEN** the command is allowed, and the check ran in `/example/repo`

#### Scenario: Any other prefix
- **WHEN** the prefix uses `;`, a newline or `||`, a relative path, `..`, `~`, a variable or
  substitution, a second command, or a `cd` option
- **THEN** the command is blocked and no subprocess runs

#### Scenario: Directory does not exist
- **WHEN** the check cannot run in the named directory
- **THEN** the command is blocked
