## Why

`>lss` keeps a copy of each screenshot in the session's `working/` folder as `lss-<original name>`. In a session with several screenshots
nothing says which message each belongs to.

## What Changes

- The copy is named `lss-MESG<N>-<original name>`, where N is the number that the reply to the message will have.
- A screenshot used in two messages is kept twice, once for each.
- Sessions whose replies have no `RESP<N>` header keep the present name.

## Capabilities

### New Capabilities

### Modified Capabilities

- `hooks/last-screenshot`: the name of the copy.

## Impact

`src/hooks/last_screenshot.py`, its tests, README, CHANGELOG. Minor release (6.16.0): a name changes, no setting does. Existing copies stay as they are.
