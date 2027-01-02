# cli/ccmsg-project-path-recipient Specification

## Purpose
Lets a sender address a project by the folder it knows, resolving the path with the same rule a session uses for its own cwd so sender and recipient agree on the project.

## Requirements

### Requirement: `--to-project` accepts a folder path
`ccmsg send --to-project project:<value>` SHALL treat a value that starts with `/` or `~` as a folder path. Any other value without a `/` is a name (see "`--to-project` accepts a name that exists"), except `.` and `..`; a value containing `/` that does not start with `/` or `~`, or a value of `.` or `..`, is a relative path and SHALL be rejected with exit 2, storing nothing. A path SHALL be `~`-expanded and resolved, then mapped to the project folder that contains it: the path itself or its nearest ancestor that is a direct child of a configured session root. The message SHALL be stored with that folder's qualified name, as the folder is spelled, as the recipient, in the same store partition a session started in that folder sweeps, so sender-side and recipient-side project resolution agree. A path inside a project (a subfolder or a `cc-sessions` folder) SHALL resolve to the same project as the project folder.

When no such project folder exists (the path is outside every configured root, is a configured root itself, or no roots are configured), or the path cannot be expanded or resolved, `ccmsg send` SHALL exit non-zero, print an error naming the path, and store nothing.

#### Scenario: Absolute path
- **WHEN** `--to-project` is the absolute path of a project folder under a configured root
- **THEN** the message is stored for that project and `ccmsg list` shows `project=project:<folder name>`

#### Scenario: Home-relative path
- **WHEN** `--to-project` is a `~`-prefixed path to a project folder
- **THEN** the message is stored for that project, as for the absolute path

#### Scenario: Subfolder of a project
- **WHEN** `--to-project` is a path inside a project folder, such as its `cc-sessions/<tag>` folder
- **THEN** the message is stored for the containing project

#### Scenario: Unknown path
- **WHEN** `--to-project` is a path that is not inside any project folder of a configured root
- **THEN** `ccmsg send` exits non-zero with an error naming the path and stores no message

#### Scenario: Session roots misconfigured
- **WHEN** `--to-project` is a path and the session roots are unset or a root environment variable names a missing path or a file
- **THEN** `ccmsg send` exits 2 with the `[CST-ROOTS-CONFIG-ERROR]` message naming the problem, not a "matches no known project" error, and stores no message

#### Scenario: Relative path
- **WHEN** `--to-project` is a relative path such as `alpha/sub`, `..` or `.`
- **THEN** `ccmsg send` exits 2 with an error naming the value and stores no message

#### Scenario: Plain name
- **WHEN** `--to-project` is a plain name that a root has
- **THEN** `ccmsg send` exits 2, prints the command with the qualified name and stores no message

### Requirement: `--to-project` accepts a name that exists
`ccmsg send --to-project` SHALL accept `project:<name>` and `repo:<name>`. The message SHALL be stored with the qualified name as the folder is spelled, in the
partition of that folder, and so SHALL its sender. A name that no configured session root has SHALL be refused. A name without its kind SHALL be refused as
for every command.

#### Scenario: Qualified name
- **WHEN** `--to-project repo:project-alpha` is sent and both roots have `project-alpha`
- **THEN** the message waits for sessions in the repo only, with the recipient `repo:project-alpha`

#### Scenario: Folder whose name cannot be qualified
- **WHEN** the path of the repo `.dotfiles` is given
- **THEN** sessions in that folder get the message

### Requirement: An unknown recipient name is refused
`ccmsg send` SHALL exit 2, name the closest names and store nothing for a name that no configured session root has, or that is a link unless it leads to
a folder of the same name directly in a session root. With unset or
misconfigured session roots the error SHALL be the `[CST-ROOTS-CONFIG-ERROR]` message. `--to-partition` SHALL override the partition and skip the check.

#### Scenario: The projects root cannot be read
- **WHEN** the projects root cannot be read, a repo `project-alpha` exists, and `--to-project project-alpha` is sent
- **THEN** the exit code is 2, the message names the projects root and the command for `repo:project-alpha`, and nothing is stored

#### Scenario: Mistyped name
- **WHEN** `--to-project project:project-alhpa` is sent and only `project-alpha` exists
- **THEN** the exit code is 2, the message names `project:project-alpha`, and nothing is stored

#### Scenario: Link to another project
- **WHEN** `project-bravo` is a link to `project-alpha` and is named as the recipient
- **THEN** the exit code is 2 and the message names `project:project-alpha`

#### Scenario: Link to the repo of the same name
- **WHEN** `site` in the projects root is a link to `site` in the repos root and `--to-project project:site` is sent
- **THEN** sessions in the repo get the message, and its recipient is `repo:site`

#### Scenario: Partition given
- **WHEN** `--to-project project:elsewhere --to-partition projects/elsewhere` is sent and there is no such folder
- **THEN** the message is stored in that partition

### Requirement: Waiting messages are delivered in every form they were sent in
A session in a folder of a session root SHALL get the project messages whose recipient is `<kind>:<name>` of its folder, from its partition and from
`_global`. A message that a release before 7.0.0 stored with the bare name SHALL be delivered from the folder's own partition only: in `_global` it says
no kind. A sender stored without its kind SHALL be shown as `<name> (kind not recorded)`. This SHALL hold at session start, with a prompt, at the end of a
turn, for `ccmsg deliver` and for `ccp run`.

#### Scenario: Sent with a qualified name by an older version
- **WHEN** `_global` holds a message to `project:project-alpha` and sessions start in the repo and then in the project `project-alpha`
- **THEN** only the session in the project gets it

#### Scenario: Stored with a bare name
- **WHEN** the partition `projects/project-alpha` holds a message of 6.26.0 to `project-alpha`
- **THEN** a session in the project gets it, and one in the repo `project-alpha` does not

#### Scenario: Bare name in the shared partition
- **WHEN** `_global` holds a message to `project-alpha`
- **THEN** no session gets it, in the project or in the repo

#### Scenario: Delivered by hand
- **WHEN** `_global` holds a message to `project:project-alpha` and `ccmsg deliver --project project:project-alpha` runs without `--partition`
- **THEN** it is printed, and it is not for `--project repo:project-alpha`
