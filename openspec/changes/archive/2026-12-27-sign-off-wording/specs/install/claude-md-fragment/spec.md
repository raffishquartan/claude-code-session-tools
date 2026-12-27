# Delta: install/claude-md-fragment

## MODIFIED Requirements

### Requirement: The fragment documents the 8-digit confirmation gate
The CCST-managed CLAUDE.md content SHALL include a `confirm-gate` section stating the two ways to
act on something that needs sign-off:
- An 8-digit code, when the `confirm-8digit` hook blocks the call, when an instruction asks for a
  code, or when the action cannot be undone and a check cannot settle whether it is right.
- Otherwise, checking that the action is safe and correct, doing it, and reporting what was checked,
  without stopping to ask for a go-ahead.

The section SHALL state that a failed or impossible check needs a code, and that a step the user has
reserved stays reserved. For a code it SHALL state that the code comes from the
`generate-8digit-code` skill, that the hook's printed `APPROVE` line is shown unchanged in the same
message, that only the user's own typed reply counts as confirmation, and that a blocked call is
never done another way. It SHALL state that the blocked calls are set per installation and name the
command that shows them.

#### Scenario: `confirm-gate` section installed
- **WHEN** the `confirm-gate` section is written or updated in `~/.claude/CLAUDE.md`
- **THEN** it states both ways to sign off, the rules for a code and where to see which calls are
  blocked, within its own `<!-- CCST:confirm-gate START/END -->` sentinel pair

#### Scenario: An action that a check can settle
- **WHEN** an action is not blocked, no instruction asks for a code or reserves it, and a check shows
  that it is safe and correct
- **THEN** the section tells the session to do it and report the check, not to ask for a go-ahead

#### Scenario: A check that fails
- **WHEN** the check fails or cannot be done
- **THEN** the section tells the session to use a code
