# cli/strict-project-names Specification

## Purpose
Defines which project directory names the strict (PROJ) root accepts and how tags relate to them, shared by `ccd` and `ccst move-session`.

## Requirements

### Requirement: Strict-root project names allow single dashes
A project directory directly under the strict root SHALL be accepted only if its name matches `^[a-z0-9]+(-[a-z0-9]+)*$`. Names with an underscore, an uppercase letter, a leading, trailing or doubled dash, or no characters SHALL be rejected with an error naming the rule.

#### Scenario: Dashed name
- **WHEN** the project directory is `photo-archive`
- **THEN** the name is accepted

#### Scenario: Underscore
- **WHEN** the project directory is `photo_archive`
- **THEN** it is rejected, so under Claude Code's encoding (every non-alphanumeric becomes `-`) it would share an encoded project key with `photo-archive`

#### Scenario: Malformed dashes
- **WHEN** the name is `-lead`, `trail-` or `dou--ble`
- **THEN** it is rejected

### Requirement: Tags for a dashed project start with the full project name
A tag suffix for a strict-root project SHALL start with `<project>-` followed by a label with an alphanumeric character, where `<project>` is the whole directory name, and tag derivation on a MOVE SHALL use the whole source and destination directory names.

#### Scenario: Valid and invalid suffix
- **WHEN** the project is `photo-archive`
- **THEN** `photo-archive-cleanup` is accepted and `photo-cleanup` is rejected with "must start with 'photo-archive-'"

#### Scenario: Derived tag
- **WHEN** a session tagged `20260101-scratch-tidy` moves from `scratch` into `photo-archive`
- **THEN** its tag becomes `20260101-photo-archive-tidy`

### Requirement: ccd prompts compare the whole project name
`ccd`'s typo and missing-prefix prompts SHALL compare as many leading dash-separated tag terms as the project name has, and SHALL NOT prompt for a tag that already starts with the full project name.

#### Scenario: Correct tag
- **WHEN** the project is `photo-archive` and the tag is `photo-archive-tidy`
- **THEN** no prompt is shown

#### Scenario: Typo in a dashed name
- **WHEN** the tag is `photo-archve-tidy`
- **THEN** the typo prompt offers `photo-archive-tidy`

### Requirement: A tag that names another project is explained
When a tag for a strict-root project does not start with that project's name, and its leading terms equal or are one letter away from the name of
another project in the same root, `ccd` SHALL refuse it with an error that names that project, says whether the tag starts with the name or
only looks like it, and gives the tag with the current project's name in front. When several names are as close, it SHALL name the longest.

#### Scenario: Exact name
- **WHEN** the project is `garden`, a project `home` exists and the tag is `home-server`
- **THEN** the error says that the tag starts with the name of another project (`home`) and gives `garden-home-server`

#### Scenario: Near miss
- **WHEN** the tag is `hope-server`
- **THEN** the error says that the tag looks like it starts with the name of `home`

#### Scenario: Dashed names
- **WHEN** the project is `photo-archive`, a project `photo` exists and the tag is `photo-tidy`
- **THEN** the error names `photo` and gives `photo-archive-photo-tidy`

### Requirement: Another project's exact name is not a typo
`ccd` SHALL NOT offer to correct a tag that starts with another project's exact name to the current project's name, unless that other
name has fewer dash-separated terms than the current one.

#### Scenario: Two project names that differ by one letter
- **WHEN** projects `home` and `hope` exist, the project is `home` and the tag is `hope-server`
- **THEN** there is no typo prompt, and the error names `hope`

#### Scenario: A typo of a dashed name
- **WHEN** projects `photo` and `photo-archive` exist, the project is `photo-archive` and the tag is `photo-archve-tidy`
- **THEN** `ccd` offers `photo-archive-tidy`
