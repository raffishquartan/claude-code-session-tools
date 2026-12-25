## Why

Nothing shows that an installation still blocks what its owner believes is gated: a changed list, mode, exception, registration or
project setting silently opens it.

## What Changes

- `ccst gate verify` runs each action on an owner-supplied list through the installed hook with no code and fails if it would run.
- A bundled daily job runs it where a list exists.

## Capabilities

### New Capabilities

### Modified Capabilities

- `hooks/confirm-8digit-gate`: adds the installation check.

## Impact

New `lib/gate_verify.py`, `ccst gate verify`, a bundled job, README. No change to the gate.
