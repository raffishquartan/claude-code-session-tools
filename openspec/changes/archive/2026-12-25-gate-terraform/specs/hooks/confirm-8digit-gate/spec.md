## ADDED Requirements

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
destroyed, replaced and forgotten addresses equal those in the command. In a Claude Code session it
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
(data stores, buckets, keys, secrets, queues, zones, registries, identities and containers of other
resources), removes more than 20 resources, holds action invocations or deferred changes, creates or
destroys a resource with provisioners, errored, is over 24 hours old, or has an action it does not
know. `CCST_TF_PROTECTED_TYPES` SHALL add protected types and remove none.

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

## MODIFIED Requirements

### Requirement: Shell actions of configured kinds need a code

When `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` names one or more kinds (`publish`, `cloud-delete`,
`sharing`, `gate-config`, `terraform`), a shell command that performs an action of a named kind
SHALL be blocked unless a code approves it, or, where another requirement says so, whatever code is
given. A name that is not a kind SHALL turn all kinds on. With the variable unset or empty no shell
command SHALL be affected.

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
