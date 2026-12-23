## MODIFIED Requirements

### Requirement: Each rule has a fixed verdict name
The verdict SHALL be one of: `delete-opaque`, `delete-outside-allowed`, `inline-delete`,
`delete-by-move`, `inline-delete-by-move`, `script-file`, `heredoc`, `gh-api-delete`,
`gh-release-delete`, `gh-repo-delete`, `gh-secret-delete`, `gh-variable-delete`, `gh-issue-delete`,
`gh-graphql-delete`, `curl-mutation`, `curl-data`, `sudo`, `opentabs-self-approval`, `telemetry-read`,
`git-branch-force-delete`, `git-push-delete`, `git-push-force`, `git-worktree-force-remove`, `git-stash-clear`,
`unreadable-code`, `analysis-error`.

#### Scenario: Every refusal has a listed verdict
- **WHEN** any command is blocked
- **THEN** its verdict is in the list

#### Scenario: Unreadable code verdict
- **WHEN** the hook blocks `echo cm0gLXJmIH4K | base64 -d | sh`
- **THEN** the telemetry row's verdict is `unreadable-code` and its detail is `trigger=stdin-code`
