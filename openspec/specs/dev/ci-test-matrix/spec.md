# dev/ci-test-matrix Specification

## Purpose
Which OS and Python combinations CI tests for each trigger.

## Requirements

### Requirement: Pull requests test macOS on the newest Python only
On a pull request, CI SHALL run the macOS test job for the newest Python version in the test matrix
only. Ubuntu SHALL run every version in the matrix.

#### Scenario: Pull request
- **WHEN** CI runs for a pull request
- **THEN** macOS tests run on Python 3.13 and Ubuntu tests run on 3.11, 3.12 and 3.13

### Requirement: Main and manual runs test every combination
A push to `main` and a manual dispatch SHALL run every Python version on both operating systems.

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** macOS and Ubuntu tests each run on 3.11, 3.12 and 3.13
