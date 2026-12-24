# Proposal

## Why

Workstream status goes stale: the close-out skill does not update it, mirroring does not either, and
each project names its status fields its own way. A long-lived session may never run the close-out.

## What Changes

- A written standard for `workstream-status` and `deadlines` records, shipped with
  `pm-project-layout-reference`, including one shared "update the workstreams this session touched" step.
- `pm-update-central-files` runs that step.
- `pm-project-mirror-reference` runs it at the end of every mirroring run, and the mirror skill
  generator's template carries it.

First of seven stacked changes. Actions, links, hand-offs, enforcement and the due-items command come later.

## Capabilities

### New Capabilities
- `skills/pm-records-standard`: the record types, allowed values and the shared update step.

### Modified Capabilities
- `skills/pm-update-central-files`: runs the shared step.
- `skills/pm-project-mirror-reference`: runs it when a mirroring run ends.
- `skills/pm-create-project-mirror-skill`: the template carries it.
- `skills/pm-do-project-weekly-orchestration`: follow-ups and wrap-up follow the standard. Its thread
  wording is left to the hand-off change.

## Impact

The layout reference and schema design skills point to the standard. Skill text and tests only. No code, schema or data-format change. Minor version bump.
