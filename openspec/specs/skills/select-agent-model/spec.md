# skills/select-agent-model Specification

## Purpose

Defines what the skill must tell a session about choosing a subagent's model: a use for each model
family, when the user decides, when to load the skill, and how it shows its own age.

## Requirements

### Requirement: The skill gives a use for each model family
The `select-agent-model` skill SHALL give, for each of `haiku`, `sonnet`, `opus` and `fable`, the kinds
of task it is for and the kinds it is not for, with `sonnet` as the default, and keep the rule that the
agent's prompt states the chosen model on its first line, after any session tag. It SHALL name the model id
each family was reviewed as, matching `reviewed-models.json`.

#### Scenario: Mechanical work
- **WHEN** a task is listing, fetching, reformatting or labelling to a fixed rule, and its output can be checked
- **THEN** the skill points to `haiku`

#### Scenario: Review of executable code
- **WHEN** a task is reviewing a diff that changes executable code
- **THEN** the skill points to `opus`

#### Scenario: Applying decisions already made
- **WHEN** a task applies review findings or edits that are already written down
- **THEN** the skill points to `sonnet`

#### Scenario: Ids match the record
- **WHEN** the skill text and `reviewed-models.json` are compared
- **THEN** every recorded model id appears in the skill text and the skill names no other model id

### Requirement: Fable needs the user's agreement
The skill SHALL say that `fable` is dispatched only when the user asked for it or agreed to it for that
task, SHALL give the reason (twice Opus's input and output price, and it can bill to usage credits), and SHALL say when
proposing it is reasonable.

#### Scenario: Opus fell short
- **WHEN** an Opus attempt at a hard task was not good enough
- **THEN** the skill says to propose Fable to the user, not to dispatch it

### Requirement: The skill says when it applies
The skill and its frontmatter description SHALL ask for it to be loaded before a session's first Agent call and reapplied, without reloading, when the
kind of task changes. The table SHALL apply to every dispatch, including one another skill asks for. It SHALL say that built-in agents which choose their own model need no `model`,
that a fork uses the session's model, and that any other agent without `model` normally inherits the session's.

#### Scenario: Batch of similar agents
- **WHEN** a session dispatches many agents of the same kind
- **THEN** the skill is loaded once and the choice is made once

### Requirement: The skill reports when it is out of date
The skill SHALL tell the session to compare the recorded ids with any newer model ids the session has
been told about, to tell the user when a family is newer than the record, and to name `ccst models check`.

#### Scenario: A newer model is known to the session
- **WHEN** the session knows of a newer model in a recorded family
- **THEN** it tells the user once that the skill needs a review, and still uses the table meanwhile
