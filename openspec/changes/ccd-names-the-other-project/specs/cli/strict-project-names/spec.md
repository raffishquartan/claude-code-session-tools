## ADDED Requirements

### Requirement: A tag that names another project is explained
When a tag for a strict-root project does not start with that project's name, and its leading terms equal or are one letter away from the name of
another project in the same root, `ccd` SHALL refuse it with an error that names that project, says whether the tag starts with the name or
only looks like it, and gives the command with the current project's name in front. When several names are as close, it SHALL name the longest.

#### Scenario: Exact name
- **WHEN** the project is `garden`, a project `home` exists and the tag is `home-server`
- **THEN** the error says that the tag starts with the name of another project (`home`) and gives `ccd garden-home-server`

#### Scenario: Near miss
- **WHEN** the tag is `hope-server`
- **THEN** the error says that the tag looks like it starts with the name of `home`

#### Scenario: Dashed names
- **WHEN** the project is `photo-archive`, a project `photo` exists and the tag is `photo-tidy`
- **THEN** the error names `photo` and gives `ccd photo-archive-photo-tidy`
