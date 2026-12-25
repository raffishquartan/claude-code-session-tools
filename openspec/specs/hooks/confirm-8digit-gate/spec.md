# hooks/confirm-8digit-gate Specification

## Purpose
The 8-digit confirmation gate: which calls it stops, what a typed code approves, and how it fails.

## Requirements

### Requirement: Enforcement is the default
The gate SHALL block an unconfirmed gated call unless `CCST_ENFORCE_8DIGIT` is `warn`.

#### Scenario: Variable unset
- **WHEN** a gated tool is called with no code and the variable is unset
- **THEN** the gate exits 2

### Requirement: Failure blocks

While enforcing, the gate SHALL exit 2 when it cannot decide, including for a tool input that is not an object. While a gated
list or a kind of shell action is configured and enforcement is on, the installed registration SHALL set `onFailure` to `block`;
otherwise it SHALL not.

#### Scenario: Unreadable input
- **WHEN** the hook input is not a JSON object
- **THEN** the gate exits 2

#### Scenario: Existing installation
- **WHEN** hooks are synced on an installation that already has the registration without `onFailure`
- **THEN** the key is added

#### Scenario: Warn-only rollback
- **WHEN** hooks are synced with `CCST_ENFORCE_8DIGIT=warn` in settings
- **THEN** the key is removed

### Requirement: A code approves named actions only

Each gated call SHALL have an approval line naming the tool, what is to be approved with shortened values (recipient keys first)
and an identifier of exactly that. For a listed tool this is every input key; for a shell command it is the kinds, what it does,
the command and the folder. Only free-text values such as a message body SHALL be shortened, showing their length and end.
A code SHALL approve a call only when exactly one assistant message offered it; the user neither replied nor refused anything
between that message and the code; that message holds the line as a whole line in a code block fenced at the start of a line; it
has no control or invisible characters; and outside its blocks it has no `<`, `]:`, other fence or other eight-digit number.

#### Scenario: Line missing from the offer
- **WHEN** the offer does not contain the call's approval line
- **THEN** the call is blocked and the message gives the line to show

#### Scenario: Long input
- **WHEN** the input has a long body and a recipient
- **THEN** the line shows the recipient

#### Scenario: Two codes
- **WHEN** one message offers two codes
- **THEN** neither approves anything

#### Scenario: Several lines
- **WHEN** the offer contains two approval lines and the user types the code
- **THEN** each of the two calls runs once

### Requirement: Only the human approves
The code SHALL be read from the latest message the transcript marks as human, typed directly or queued while Claude worked.
Tool results, task and agent notifications and injected text SHALL be ignored. An interrupt after the code SHALL cancel it. A code
SHALL expire 30 minutes after it is typed.

#### Scenario: Forged prompt
- **WHEN** the code arrives in a user record with no human origin
- **THEN** the call is blocked

#### Scenario: Notification between code and call
- **WHEN** a task notification arrives after the user typed the code
- **THEN** the code still applies

#### Scenario: Later human message
- **WHEN** the user types anything else after the code
- **THEN** the code no longer applies

### Requirement: One use per approved action
The gate SHALL record each use and SHALL block a second call with the same code and action from any session or subagent.
`ccst gate log` SHALL list the uses.

#### Scenario: Repeat
- **WHEN** an approved call has run and the same call is made again
- **THEN** it is blocked

### Requirement: An installation can be checked
`ccst gate verify` SHALL fail when any action on the owner's list would run without a code, when the gate's registration does not
block every tool on failure as configured, or when a project's settings change the gate. It SHALL send no notification and use none
of the real ledger or markers.

#### Scenario: Marker-only exception
- **WHEN** a listed action is exempted by a marker alone
- **THEN** the check fails and names the marker

#### Scenario: No list
- **WHEN** there is no list and `--if-configured` is given
- **THEN** the command succeeds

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

### Requirement: The gate's own configuration is protected

When `gate-config` is on, writing to Claude Code settings or hooks, the gate's ledger or required
list, or removing or replacing the installed gate SHALL need a code, whether by shell command or
by a file-writing tool. Reading those files SHALL NOT.

#### Scenario: Editing settings with a file tool

- **WHEN** a file-writing tool targets a Claude Code settings file
- **THEN** the call is blocked without a code

#### Scenario: Reading settings

- **WHEN** a command only reads a settings file
- **THEN** no code is needed

### Requirement: A shell approval binds the command and folder

The approval line SHALL name the kinds, say what the command does, and show the command and the
folder. A code SHALL NOT approve a different command or the same command in another folder.
Configured exceptions SHALL NOT apply to shell actions.

#### Scenario: Script edited after approval

- **WHEN** a code was given for a command that runs a script and the script's content changes
- **THEN** it is blocked

#### Scenario: Same command elsewhere

- **WHEN** a code was given for a command in one folder and the command runs in another
- **THEN** it is blocked

### Requirement: A push hook backs the gate

`ccst gate pre-push` SHALL refuse a push to a protected branch or tag made from a Claude Code
session unless the gate approved a publish action for that session from the same repository in the last 30 minutes. Outside
a Claude Code session it SHALL allow every push. When `CCST_GATE_BRANCH_PUSHES` is `free`, it SHALL also allow a
protected branch to be created or moved forward without an approval.

#### Scenario: A script pushes to main

- **WHEN** a session runs a script that pushes to main and no publish action was approved
- **THEN** the push hook refuses the push

### Requirement: Raw Terraform apply is refused

With the `terraform` shell action on, the gate SHALL refuse, whatever approval the transcript holds,
a shell command that runs `terraform`, `tofu` or `terragrunt` `apply`, `destroy` or `test`, directly,
through a wrapper, container or script, or with a subcommand or state arguments worked out when it
runs. In warn-only mode it SHALL warn instead.

#### Scenario: Raw apply

- **WHEN** a session runs `terraform -chdir=infra apply plan.tfplan`
- **THEN** it is blocked and the message names `ccst tf review`

#### Scenario: Planning

- **WHEN** a session runs `terraform plan -destroy -out=x.tfplan`
- **THEN** no code is asked

### Requirement: Reviewing a plan applies nothing

`ccst tf review` SHALL print what a saved plan creates, updates, destroys, replaces and stops
managing, without attribute values other than the id or name of removed objects, and SHALL print the
apply command only for a plan that may be applied.

#### Scenario: Protected plan

- **WHEN** the plan destroys a database instance
- **THEN** no apply command is printed

### Requirement: Guarded apply needs a code naming what it removes

`ccst tf apply` SHALL need a code, given only to a command that stands alone in the form the review
prints. It SHALL apply only a private copy of a plan file whose digest, create and update counts and
destroyed, replaced and forgotten addresses, and import and move counts, equal those in the command. In a Claude Code session it
SHALL also require the gate's unspent record of a used code for that digest.

#### Scenario: Computed argument

- **WHEN** the digest or an address comes from a substitution or variable, or another command is on
  the line
- **THEN** it is blocked and no code can approve it

#### Scenario: Plan changed after review

- **WHEN** the plan file's digest differs from `--sha256`
- **THEN** nothing is applied

#### Scenario: Run without the gate

- **WHEN** a script in a session runs `ccst tf apply` and no code was used for that plan
- **THEN** nothing is applied

### Requirement: Some plans are never applied by a session

`ccst tf apply` SHALL refuse a plan that destroys, replaces or forgets a protected resource type
(data stores, buckets, keys, secrets, queues, zones, registries, user identities and containers of other
resources), removes more than 20 resources, holds action invocations or deferred changes, creates or
destroys a resource with provisioners, errored, is over 24 hours old, or has an action it does not
know. `CCST_TF_PROTECTED_TYPES` SHALL add protected types and remove none.

It SHALL also refuse a plan that destroys resources while a `removed` block in its configuration has a
provisioner. A running apply SHALL receive at most one interrupt and SHALL NOT be killed.

#### Scenario: Database replaced

- **WHEN** the plan replaces a database instance
- **THEN** nothing is applied, whatever was approved

### Requirement: Changing Terraform state needs a code

`state rm`, `mv`, `push` and `replace-provider`, `workspace delete`, `import`, `taint`, `untaint`,
`refresh`, `force-unlock`, `init -migrate-state`, and other tools, build targets and remote triggers
that apply SHALL need a code.

#### Scenario: State removal

- **WHEN** a session runs `terraform state rm aws_instance.a`
- **THEN** it is blocked until a code for that command is given

### Requirement: Replacing unrecoverable content needs a code

With the `overwrite` shell action on, a call that would replace or discard the content of an existing
non-empty file that git cannot restore SHALL be blocked unless a code approves it, on an approval
line whose first field names the files. A file this session created by writing new content to it, content
this session's `Write` or `Edit` last left, a temporary folder and a partial edit SHALL NOT need one.

#### Scenario: Untracked file

- **WHEN** `Write` targets an existing untracked file the session did not create
- **THEN** it is blocked without a code

#### Scenario: Committed file

- **WHEN** a command redirects into a tracked file with no uncommitted changes
- **THEN** no code is asked

#### Scenario: Discarding changes

- **WHEN** a command runs `git reset --hard` with uncommitted changes
- **THEN** it is blocked without a code

### Requirement: Branch pushes can be freed of the code

`CCST_GATE_BRANCH_PUSHES` SHALL be `code` unless set to `free`; any other value SHALL mean `code`. With `free`, the gate
SHALL NOT ask for a code to update a branch by `git push`, a pull request merge, `gh repo sync`, or a GitHub API merge or
file commit. It SHALL still ask for a code to force-push or delete a protected branch, for tags, releases, publications,
API ref changes, `gh pr merge --admin`, a push that skips the push hook, and a push to a protected or unknown
destination whose refs or folder cannot be known. `free` SHALL NOT ask for a code where `code` would not.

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
