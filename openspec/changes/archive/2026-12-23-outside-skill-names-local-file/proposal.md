## Why

The test that keeps shipped skills self-contained lists skill names from outside the package, some
of them private to the maintainer. A public repository should not list a user's own skills.

## What Changes

- The list of private names moves to a local file, `~/.config/ccst/outside-skills` (one name per
  line), or the file named by `CCST_OUTSIDE_SKILLS_FILE`. The repository keeps only public names.
- Test examples use invented names.
- Without the file, the check keeps its form-based detection (slash names, names next to "skill").

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `skills/shipped-skill-references`: where the list of known outside names comes from.

## Impact

`tests/test_shipped_skill_references.py`, `docs/personal-details-guard.md`. Nothing in the
installed package changes, so no release.
