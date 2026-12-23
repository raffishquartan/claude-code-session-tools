# dev/ci-run-efficiency Specification

## Purpose
TBD - created by archiving change ci-parallel-tests. Update Purpose after archive.

## Requirements

### Requirement: CI runs the tests in parallel
CI SHALL run the test suite across the runner's processors.

#### Scenario: Test job
- **WHEN** a CI test job runs the suite
- **THEN** the tests are distributed over one worker per available processor

### Requirement: A newer pull-request run cancels the older one
A CI run for a pull request SHALL cancel the unfinished earlier run for the same pull request. A
run that runs no jobs, a run on `main` and a manual run SHALL neither cancel nor be cancelled.

#### Scenario: New commits are pushed to a pull request
- **WHEN** commits are pushed while CI is running for that pull request
- **THEN** the earlier run is cancelled

#### Scenario: Only the title or body is edited
- **WHEN** a pull request's title or body is edited while CI is running for it
- **THEN** the running CI continues

#### Scenario: Two commits land on main
- **WHEN** a second commit is pushed to `main` while CI is running for the first
- **THEN** both runs complete

### Requirement: CI jobs have a time limit
Every job of the CI workflow SHALL have a time limit, so that a hung job stops.

#### Scenario: A job hangs
- **WHEN** a test job runs for 15 minutes, or an install check for 5 minutes
- **THEN** the job is stopped and reported as failed
