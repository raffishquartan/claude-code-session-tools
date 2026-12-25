## ADDED Requirements

### Requirement: Branch pushes can be freed of the code

`CCST_GATE_BRANCH_PUSHES` SHALL be `code` unless set to `free`; any other value SHALL mean `code`. With `free`, the gate
SHALL NOT ask for a code to update a branch by `git push`, a pull request merge, `gh repo sync`, or a GitHub API merge or
file commit. It SHALL still ask for a code to force-push or delete a protected branch, for tags, releases, publications,
API ref changes, and for a push whose refs cannot be known.

#### Scenario: Freed push to main

- **WHEN** the setting is `free` and a session runs `git push origin main` or `gh pr merge 5`
- **THEN** no code is needed

#### Scenario: Tag or release while freed

- **WHEN** the setting is `free` and a session pushes a tag or creates a release
- **THEN** the command is blocked without a code

#### Scenario: Rewriting main while freed

- **WHEN** the setting is `free` and a session force-pushes to or deletes a protected branch
- **THEN** the command is blocked without a code

#### Scenario: Push hook while freed

- **WHEN** the setting is `free` and the push hook sees a fast-forward of `main` from a session
- **THEN** it allows it, and it still refuses a tag, a deletion or a non-fast-forward of `main` without an approval

#### Scenario: Unset

- **WHEN** the setting is unset
- **THEN** a push to `main` needs a code

## MODIFIED Requirements

### Requirement: Shell actions of configured kinds need a code

When `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` names one or more kinds (`publish`, `cloud-delete`,
`sharing`, `gate-config`, `terraform`, `overwrite`), a shell command that performs an action of a named kind
SHALL be blocked unless a code approves it, or, where another requirement says so, whatever code is
given. A name that is not a kind SHALL turn all kinds on. With the variable unset or empty no shell
command SHALL be affected.

When `CCST_GATE_BRANCH_PUSHES` is `free`, updating a branch is not a publish (see "Branch pushes can be freed of the
code"); the scenarios below describe the default, `code`.

#### Scenario: Push to a protected branch

- **WHEN** `publish` is on and a command pushes to a protected branch, however the branch is
  spelled (explicit, `HEAD:main`, a bare push from that branch or one tracking it, all or mirror,
  through a wrapper or nested shell)
- **THEN** the command is blocked and the message gives the approval line

#### Scenario: Push to another branch

- **WHEN** a command pushes a branch that is not protected and no tag
- **THEN** no code is needed

#### Scenario: Destination cannot be worked out

- **WHEN** a push's destination cannot be determined from the command and the repository
- **THEN** it is treated as a publish

#### Scenario: Text that only mentions an action

- **WHEN** a command mentions a push inside a commit message or a search pattern
- **THEN** no code is needed

#### Scenario: Branch or tag changed earlier in the line

- **WHEN** a command checks out a protected branch and then pushes, or creates a tag and pushes it
- **THEN** it is treated as a publish

#### Scenario: Monitor

- **WHEN** a gated action is given to the `Monitor` tool
- **THEN** it is blocked like a `Bash` command

#### Scenario: Detection fails

- **WHEN** the gate fails while working out what a command does
- **THEN** the command is blocked, and a code can approve it, unless the `terraform` kind is on and
  the command mentions a Terraform apply or destroy, when no code can

#### Scenario: Releases, merges, cloud deletes and sharing

- **WHEN** a kind is on and a command merges a pull request, publishes a release or package,
  deletes a cloud resource or stored object, or widens who can reach something
- **THEN** the command is blocked without a code

### Requirement: A push hook backs the gate

`ccst gate pre-push` SHALL refuse a push to a protected branch or tag made from a Claude Code
session unless the gate approved a publish action for that session from the same repository in the last 30 minutes. Outside
a Claude Code session it SHALL allow every push. When `CCST_GATE_BRANCH_PUSHES` is `free`, it SHALL also allow a
protected branch to be created or moved forward without an approval.

#### Scenario: A script pushes to main

- **WHEN** a session runs a script that pushes to main and no publish action was approved
- **THEN** the push hook refuses the push
