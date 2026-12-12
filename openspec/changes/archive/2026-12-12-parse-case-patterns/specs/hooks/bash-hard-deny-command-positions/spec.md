## ADDED Requirements

### Requirement: Case patterns are not command positions
The hook SHALL treat the patterns of a `case` statement as data, and the commands in its lists,
and substitutions in its word or patterns, as command positions.

#### Scenario: Catch-all pattern
- **WHEN** a command contains `case "$s" in completed*) true;; *) false;; esac`
- **THEN** it is not blocked as a delete

#### Scenario: Delete inside a case list
- **WHEN** the command is `case x in *) rm file;; esac`
- **THEN** it is blocked

#### Scenario: Not a case statement
- **WHEN** `case` is quoted, or follows a redirection or an assignment
- **THEN** the following lines are checked as commands
