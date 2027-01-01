## Why

In project `project-alpha`, with a project `home` beside it, `ccd home-server` is refused with "must start with 'project-alpha-'". `ccd` skips its
offer to add the project's name because the tag names another project, but the error does not say that, so the refusal looks arbitrary.

## What Changes

- The refusal names the other project, says whether the tag starts with its name or only looks like it, and gives the tag that starts
  the session here with that label.
- Another project's exact name is no longer offered as a typo of this project's name (`hope` in project `home`).
- Dashed project names were tried in `ccd`, `ccmsg`, `ccst pdata`, `ccst pm` and `ccst orch`: all accept them, and nothing in
  the code of `ccr`, `ccs`, `ccsched` or the `move-session` skill splits a name at a dash. Nothing changes there. The new error
  handles them on both sides.

## Capabilities

### New Capabilities

### Modified Capabilities

- `cli/strict-project-names`: the error for a tag that names another project.

## Impact

`rules.py`, `prompts.py`, their tests, README, CHANGELOG. Patch release (6.15.1).
