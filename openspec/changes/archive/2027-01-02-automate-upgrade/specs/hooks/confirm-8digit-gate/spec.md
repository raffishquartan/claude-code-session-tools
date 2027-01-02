## ADDED Requirements

### Requirement: Setting up another service needs a code

With the `gate-config` kind on, a command that runs `ccst gate setup-phone`, directly, through another program, in a shell script, in a scheduled job or as Python code
on the command line, SHALL need a code. So SHALL `ccst upgrade` on a line that makes a terminal for it or removes `CLAUDECODE`. Help, searches, commit messages and an
ordinary `ccst upgrade` SHALL need none.

#### Scenario: Setup by a session
- **WHEN** the command is `script -q /dev/null ccst gate setup-phone`
- **THEN** it needs a code

#### Scenario: Upgrade in a made terminal
- **WHEN** the command is `tmux send-keys 'ccst upgrade' Enter`
- **THEN** it needs a code

#### Scenario: Ordinary upgrade
- **WHEN** the command is `ccst upgrade --dry-run`
- **THEN** it needs none
