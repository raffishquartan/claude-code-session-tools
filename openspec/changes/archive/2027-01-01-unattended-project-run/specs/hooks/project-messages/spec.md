## ADDED Requirements

### Requirement: Messages from an unattended run are only announced
A message that an unattended run (`ccp run`) sent SHALL be announced and never given to a session to process, also when the run belongs to the same
project. The same SHALL hold for a message that a run is working on, and for every message while the record of runs cannot be read.

#### Scenario: a run writes to an open session
- **WHEN** a run of `project-alpha` sends a message to a session of `project-alpha`
- **THEN** at the end of its turn the session is not told to process it, and the user sees a notice

#### Scenario: a run has the message
- **WHEN** a run of `project-alpha` works on a message and a session of `project-alpha` ends its turn
- **THEN** the message is announced and the session is not told to process it
