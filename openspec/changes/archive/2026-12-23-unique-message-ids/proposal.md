## Why

A message id is the UTC second plus four random hex digits, and it is the table's primary key. Two
messages in one second can draw the same id, and the second send then fails. It made a CI test fail
at random (`UNIQUE constraint failed: messages.id`).

## What Changes

- A send whose id is taken draws a new id and tries again, up to 5 times. The id format is unchanged.
- Patch release 5.8.1.

## Capabilities

### New Capabilities

- `cli/message-id-uniqueness`: sending does not fail on an id clash.

### Modified Capabilities

None.

## Impact

`src/cc_session_tools/lib/messaging/service.py`, its tests, CHANGELOG, version files.
