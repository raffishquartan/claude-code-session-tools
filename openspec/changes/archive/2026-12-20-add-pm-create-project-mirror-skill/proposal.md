## Why

Each new source of project records (a mail provider, a messaging app, call recordings) has needed
a new mirror skill, written by hand on the pattern of the last one. The pattern (nine phases, a
verdict before any write, read only on the source, shared key-people and close-out text) is not
written down anywhere a new skill can be built from, so new mirror skills drift from the old ones.
The apps behind them also change over time, and nothing tells the skill when it has gone stale.

## What Changes

- Add the skill `pm-create-project-mirror-skill`: a nine-phase procedure that scopes the source,
  checks the existing mirror skills for reuse, proves one read path, fixes the unit, key and
  verdicts, chooses storage, writes the new skill on a shared template, tests it, builds in drift
  checks and says where to register it.
- Reference files: scope questions, design guidance (access, unit and verdict model, storage,
  tests), the skill template and registration steps, and a keeping-up-to-date guide that treats
  messaging apps (WhatsApp and similar) as the fastest drifting source.
- Marker-phrase tests pin the hard stops and the phase table.

## Capabilities

### New Capabilities

- `skills/pm-create-project-mirror-skill`: the procedure for creating a mirror skill.

### Modified Capabilities

None.

## Impact

Installed with `ccst install-everything --apply`. No code outside the skill and its tests changes.
It assumes `pm-project-mirror-reference` (previous change in this stack).
