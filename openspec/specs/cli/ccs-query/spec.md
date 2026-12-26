# cli/ccs-query Specification

## Purpose
Find sessions with an expression over their names, contents and figures, and print them as records with exact counts.

## Requirements

### Requirement: Sessions can be searched with an expression
`ccs --where EXPR` SHALL list the sessions for which the expression is true. Terms SHALL combine with `AND` (also implied between two terms),
`OR`, `NOT` and parentheses, `NOT` binding tightest and `OR` loosest. The words SHALL be operators only in capitals and unquoted.

#### Scenario: Fields and operators together
- **WHEN** the expression is `(name:prod OR name:staging) AND content:"roll back" AND msgs:>10`
- **THEN** only sessions named prod or staging that contain "roll back" and have more than ten typed messages are listed

#### Scenario: AND binds tighter than OR
- **WHEN** the expression is `name:prod OR name:staging msgs:1`
- **THEN** every session named prod is listed, whatever its number of messages

### Requirement: Text terms
`name:`, `path:`, `machine:` and `model:` SHALL match when the field contains the text, `uuid:` when it starts with it, and `content:` when
a message in the session's transcripts, tool input and output included, or a file in its `working/` or `out/` contains it. A term without a
field SHALL search the name.

#### Scenario: The word is only in the project's path
- **WHEN** a session's working folder contains "rollback" and no message or file does
- **THEN** `content:rollback` does not match it

#### Scenario: Text with quotes and accents
- **WHEN** a transcript holds `say "hi" café` and the term is `content:"say \"hi\" café"`
- **THEN** the session matches

### Requirement: Number terms
Every count field SHALL take a number with `>`, `>=`, `<`, `<=`, `=`, `!=` or no operator, which means `=`. A session whose count is not known
SHALL match none of them.

#### Scenario: No transcript on this machine
- **WHEN** a session has no transcript here
- **THEN** `tools:!=0` and `tools:0` do not match it

### Requirement: An expression that cannot be read is refused
`ccs` SHALL exit with code 2 and say what is wrong for an empty expression, an unknown field, a missing value, a count that is not a number, an
unclosed quote or parenthesis, a missing term, or a count without its colon (`msgs>10`).

#### Scenario: An unknown field
- **WHEN** the expression is `size:3`
- **THEN** the message names the field and lists the ones that exist

### Requirement: Sessions can be printed as records
`ccs --records json|csv` SHALL print one record per session folder, always with the same fields in the same order. Messages, replies with
their tokens, and tool calls SHALL each count once per id, over all transcripts of the session. A value that is not known SHALL be null in
JSON and empty in CSV.

#### Scenario: A forked session
- **WHEN** a session has two transcripts that share their first replies
- **THEN** there is one record, and the shared replies count once

#### Scenario: A damaged transcript
- **WHEN** a line of a transcript is cut short or has an unexpected shape
- **THEN** that line is skipped and everything else is counted

#### Scenario: A reply written over several lines
- **WHEN** one reply is on three lines of the transcript, each with the same id and usage
- **THEN** its tokens are counted once

### Requirement: Only a session without typed messages is empty
`--emptiness only` SHALL list a session only when none of its transcripts has a message the user typed, including one typed while Claude was
working. A user line that cannot be understood SHALL count as a message.

#### Scenario: A fork with work in it
- **WHEN** a session has one empty transcript and one with a typed message
- **THEN** `--emptiness only` does not list it

### Requirement: Records can be grouped
With `--group-by FIELD`, `--records` SHALL print one row per value of the field, most sessions first: the number of sessions, how many of
them have a transcript, and the total of each count. A total SHALL be null when none has one, and a reply in several sessions of a group
SHALL count once.

#### Scenario: Tokens per project
- **WHEN** the command is `ccs --global --records csv --group-by path`
- **THEN** there is one row per project folder with its total tokens
