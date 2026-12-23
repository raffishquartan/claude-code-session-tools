## Why

The package declares `requires-python = ">=3.11"`, so installers can run it on Python 3.14, but CI
tests 3.11 to 3.13 only. Nothing would catch a 3.14 failure before a user does. The suite passes
locally on 3.14.

## What Changes

- The CI test matrix gains Python 3.14. 3.11 stays, because the package still supports it.
- 3.14 becomes the newest version, so a pull request now tests macOS on 3.14 only.
- The package classifiers list 3.14, and a test keeps the matrix and the classifiers equal.
- Patch release 5.4.3, so that the published metadata states 3.14 support.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dev/ci-test-matrix`: scenarios name 3.14, and a requirement ties the matrix to the declared
  versions.

## Impact

`.github/workflows/ci.yml`, `pyproject.toml`, `uv.lock`, `tests/test_ci_workflow.py`,
`CHANGELOG.md`. A pull request gains one Ubuntu job; a push to `main` gains one Ubuntu and one
macOS job.
