# cli/strict-project-names Specification

## Purpose
Defines which project directory names the strict (PROJ) root accepts and how tags relate to them, shared by `ccd` and `ccst move-session`.

## Requirements

### Requirement: Strict-root project names allow single dashes
A project directory directly under the strict root SHALL be accepted only if its name matches `^[a-z0-9]+(-[a-z0-9]+)*$`. Names with an underscore, an uppercase letter, a leading, trailing or doubled dash, or no characters SHALL be rejected with an error naming the rule.

#### Scenario: Dashed name
- **WHEN** the project directory is `evernote-migration`
- **THEN** the name is accepted

#### Scenario: Underscore
- **WHEN** the project directory is `evernote_migration`
- **THEN** it is rejected, so under Claude Code's encoding (every non-alphanumeric becomes `-`) it would share an encoded project key with `evernote-migration`

#### Scenario: Malformed dashes
- **WHEN** the name is `-lead`, `trail-` or `dou--ble`
- **THEN** it is rejected

### Requirement: Tags for a dashed project start with the full project name
A tag suffix for a strict-root project SHALL start with `<project>-` followed by a label with an alphanumeric character, where `<project>` is the whole directory name, and tag derivation on a MOVE SHALL use the whole source and destination directory names.

#### Scenario: Valid and invalid suffix
- **WHEN** the project is `evernote-migration`
- **THEN** `evernote-migration-cleanup` is accepted and `evernote-cleanup` is rejected with "must start with 'evernote-migration-'"

#### Scenario: Derived tag
- **WHEN** a session tagged `20260101-scratch-tidy` moves from `scratch` into `evernote-migration`
- **THEN** its tag becomes `20260101-evernote-migration-tidy`

### Requirement: ccd prompts compare the whole project name
`ccd`'s typo and missing-prefix prompts SHALL compare as many leading dash-separated tag terms as the project name has, and SHALL NOT prompt for a tag that already starts with the full project name.

#### Scenario: Correct tag
- **WHEN** the project is `evernote-migration` and the tag is `evernote-migration-tidy`
- **THEN** no prompt is shown

#### Scenario: Typo in a dashed name
- **WHEN** the tag is `evernote-migraton-tidy`
- **THEN** the typo prompt offers `evernote-migration-tidy`
