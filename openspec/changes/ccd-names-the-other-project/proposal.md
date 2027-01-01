## Why

In project `project-alpha`, with a project `home` beside it, `ccd home-server` is refused with "must start with 'project-alpha-'". `ccd` skips its
offer to add the project's name because the tag names another project, but the error does not say that, so the refusal looks arbitrary.

## What Changes

- The refusal names the other project, says whether the tag starts with its name or only looks like it, and prints the command that starts
  the session here with that label.
- Dashed project names were tried in `ccd`, `ccmsg`, `ccst pdata`, `ccst pm` and `ccst orch`: all accept them. Nothing changes there. The new error
  handles them on both sides.

## Capabilities

### New Capabilities

### Modified Capabilities

- `cli/strict-project-names`: the error for a tag that names another project.

## Impact

`rules.py`, `prompts.py`, their tests, README, CHANGELOG. Patch release (6.15.1).
