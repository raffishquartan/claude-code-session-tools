## MODIFIED Requirements

### Requirement: New mirror skills run the workstream update
The mirror skill template's phase 9 SHALL run the cross-check, the shared workstream update step and the list of what arrived before the offer,
keeping nine phases.

#### Scenario: A new mirror skill is written
- **WHEN** a skill is created from the template
- **THEN** its phase 9 runs those three steps and then makes the offer

## ADDED Requirements

### Requirement: The mirror labels are the one exception to read only
The hard stop against changing the source SHALL allow a mail source's two mirror labels and nothing else, and the template's discovery phase SHALL include
the request label for a mail source.

#### Scenario: A new mail mirror skill
- **WHEN** a mirror skill is created for a mail source
- **THEN** it searches the request label and may change only the two labels
