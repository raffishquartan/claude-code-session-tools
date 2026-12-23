## MODIFIED Requirements

### Requirement: Delete refusals name the kind of trigger
A `delete-outside-allowed` refusal SHALL carry one trigger identifier: `target-outside-allowed`,
`no-session-scratchpad`, `link-or-move-in-command`, `opaque-command`, or the first reason the
targets cannot be known: `dynamic-command-word`, `xargs-targets`, `rmdir-parents`,
`find-files0-from`, `find-follows-symlinks`, `no-literal-targets`, `delete-option:tar`,
`delete-option:rsync`, `delete-option:git-clean`, `delete-option:rclone`, `delete-option:diskutil`,
`delete-option:zip`, `delete-option:7z`, `delete-option:trash-empty`.

#### Scenario: Targets from xargs
- **WHEN** the hook blocks `ls | xargs rm`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `xargs-targets`

#### Scenario: Plain delete
- **WHEN** the hook blocks `rm -rf build`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `target-outside-allowed`

#### Scenario: Delete option
- **WHEN** the hook blocks `git clean -fdx`
- **THEN** the rule is `delete-outside-allowed` and the trigger is `delete-option:git-clean`
