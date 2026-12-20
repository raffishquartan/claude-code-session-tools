## Why

This repository is public and published to PyPI, but tracked files still contain personal details:
a real first name, private project names, machine-specific paths, a personal email address and
other personal details. The rule against this is prose only, so nothing stops it recurring.

## What Changes

- Add `scripts/check_pii.py`, which fails when tracked files contain a home-directory path, an email
  address or a mobile number that is not an approved placeholder, or a term from an optional private
  list kept outside the repository.
- Run it from the test suite, so CI enforces the general patterns on every pull request.
- Replace all personal details in tracked files with placeholders.

## Capabilities

### New Capabilities

- `pii-guard`: an automated check that keeps personal details out of the repository while letting
  approved dummy values through without any manual approval.

### Modified Capabilities

None.

## Impact

`scripts/`, `tests/`, documentation, openspec archives, a few docstrings, three bundled skills and
their test fixtures. No runtime behaviour or public interface changes: patch release. Git history is
rewritten separately after merge and is not part of this change.
