## ADDED Requirements

### Requirement: A target holding find's placeholder is not a known path
A delete target or a moved source that holds `{}` SHALL NOT be treated as a known path. A bare `{}` operand of a delete run by `find -exec`
SHALL still stand for the start paths.

#### Scenario: Placeholder inside shell code, run from /tmp
- **WHEN** the working directory is under `/tmp` and the command is `find /home/alice/project -exec sh -c 'rm {}' \;`
- **THEN** the command is refused

#### Scenario: Bare placeholder under /tmp
- **WHEN** the command is `find /tmp/build -exec rm {} \;`
- **THEN** the command is allowed
