# dev/type-check-in-tests Specification

## Purpose
Keeps the local test run and CI in step on type checking.

## Requirements

### Requirement: The test suite runs the CI type check
The test suite SHALL include a test that runs mypy over `src` from the repository root exactly as CI does, and SHALL fail with mypy's output when mypy reports any error.

#### Scenario: Type error in src
- **WHEN** a type error exists under `src`
- **THEN** `uv run pytest` fails in the type-check test and shows the offending file and line

#### Scenario: Clean tree
- **WHEN** `src` has no type errors
- **THEN** the type-check test passes

### Requirement: The check proves it can fail
The suite SHALL include a test that runs the same mypy invocation on a seeded file containing a type error and asserts a non-zero exit with the error reported.

#### Scenario: Seeded error
- **WHEN** mypy runs on a file returning an `int` from a function annotated `-> str`
- **THEN** it exits 1 and reports that line
