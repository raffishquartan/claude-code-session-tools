## ADDED Requirements

### Requirement: Remote refs removed by send-pack are refused
Rule 14 SHALL block, without any query, `git send-pack` with a refspec that has an empty source, `--mirror` or
`--stdin`, or with arguments from `xargs`, and a remote deletion that inline Python gives to a shell-out call as a
literal command.

#### Scenario: Empty source
- **WHEN** the command is `git send-pack origin :refs/heads/x`
- **THEN** it is blocked and no subprocess runs

#### Scenario: Ordinary send-pack
- **WHEN** the command is `git send-pack origin a:refs/heads/a`
- **THEN** rule 14 does not block it
