# cli/ccsched-suspension Specification

## Purpose
How a job suspended after repeated failures is resumed.

## Requirements

### Requirement: A successful manual run resumes a suspended job
When `ccsched run` of a suspended job succeeds, the system SHALL clear the suspension and say that
the job was resumed. A failed manual run SHALL leave the suspension unchanged.

#### Scenario: The run succeeds
- **WHEN** a suspended job is run by hand and exits with a success code
- **THEN** the job is no longer suspended and the output says it was resumed

#### Scenario: The run fails
- **WHEN** a suspended job is run by hand and fails
- **THEN** the job stays suspended

#### Scenario: A job that was not suspended
- **WHEN** a job that is not suspended is run by hand and succeeds
- **THEN** the output does not mention resuming
