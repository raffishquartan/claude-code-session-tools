## Why

The mirror skills (correspondence, dictum recordings, messaging apps and the untagged-recording
triage) share one reference skill, `pm-project-mirror-reference`: the key-parties and
key-party-selectors pdata groups, the project-profile questions, the close-out procedure and a report
renderer. It sits with the mirror skills in the personal config repository. It is generic and
depends only on `ccst pdata`, so it belongs next to the other `pm-*` reference skills here, where it
is versioned with the pdata commands it describes.

## What Changes

- Ship the skill `pm-project-mirror-reference` in this package: `SKILL.md`, three reference files,
  `scripts/render_report.py` and its tests, unchanged in behaviour.
- Remove everything specific to one installation from the text: project names become
  `project-alpha` and `project-bravo`, the recorder brand in an example becomes `recorder`, a
  family-matter wording in an example becomes neutral, and the licence line is dropped.
- The skill names the renamed mirror skills (`mirror-project-correspondence-records`,
  `mirror-project-dictum-records`, `triage-untagged-project-dictum-records`).
- Marker-phrase tests for the reference text move here (`tests/test_mirror_reference_skill.py`);
  the renderer tests move with the script and run in the normal test run.

## Capabilities

### New Capabilities

- `skills/pm-project-mirror-reference`: the shared reference skill for project mirror skills.

### Modified Capabilities

None.

## Impact

The skill is installed with `ccst install-everything` like the other bundled skills. The config
repository removes its copy and lists the skill as provided by this package once a release carries
it. No code path outside the skill changes.
