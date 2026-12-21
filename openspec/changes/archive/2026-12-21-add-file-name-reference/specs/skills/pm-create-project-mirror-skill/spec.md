## ADDED Requirements

### Requirement: Storage phase uses the shared file-name reference
The storage phase and the template's Profile phase SHALL send the author to
`pm-project-mirror-reference/references/file-names.md` for the file-name pattern, and a created skill
SHALL state its pattern as the default for its kind plus deviations, not as a copy of the tokens.

#### Scenario: New messaging-app mirror skill
- **WHEN** a mirror skill is created for a messaging app and the project states no pattern
- **THEN** the skill's storage section names the correspondence default from `file-names.md` and lists only its own deviations
