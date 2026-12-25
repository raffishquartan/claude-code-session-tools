# hooks/bash-hook-review Specification

## Purpose
One hook answers for a shell command: the hard-deny rules, then a model review.

## Requirements

### Requirement: The review runs after the rules, in one hook

The `bash-hard-deny` hook SHALL review a command only after its rules allow it. With
`CCST_REVIEW_BLOCK=1`, a `dangerous` verdict, an answer with no verdict or a review that breaks SHALL
block the command unless an 8-digit code approves that exact command in that folder.

#### Scenario: Refused by the rules

- **WHEN** the rules refuse a command
- **THEN** no model is called

#### Scenario: Dangerous verdict

- **WHEN** blocking is on and the verdict is `dangerous`
- **THEN** the command is blocked and the approval line is printed
