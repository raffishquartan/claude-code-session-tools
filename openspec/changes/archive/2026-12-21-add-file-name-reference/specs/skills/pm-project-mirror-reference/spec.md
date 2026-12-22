## ADDED Requirements

### Requirement: One file-name reference
The skill SHALL ship `references/file-names.md`, the only shipped place that states file-name
patterns for mirrored records. It SHALL define the tokens (date, time, the unknown-time token
`xxxx`, participants or sender and recipient, channel or purpose, file type, attachment suffix
`-att-<n>` appended to the parent file's basename), a default for correspondence, for messaging apps
and for calls and meetings, and the precedence project CLAUDE.md, then the mirror skill's stated
deviation, then the default.

#### Scenario: Project sets its own pattern
- **WHEN** the project CLAUDE.md states a file-name pattern
- **THEN** the reference says to use it and not the default

#### Scenario: Skill states a deviation
- **WHEN** no project pattern exists and the mirror skill states a deviation
- **THEN** the deviation applies, and the project's pattern wins if one is later set

#### Scenario: No pattern anywhere
- **WHEN** neither the project nor the mirror skill states a pattern
- **THEN** the reference gives the default for the kind of record

#### Scenario: Attachment of a call
- **WHEN** a call has an attachment
- **THEN** it is named after the call's summary file (else its transcript) with `-att-1` before the extension

#### Scenario: No copies
- **WHEN** any other shipped skill file mentions a file-name pattern
- **THEN** it points to `file-names.md` and does not repeat the pattern strings
