## Why

The approval service's interface has changed. It no longer takes tool names, a project and a code to show beside identifiers. It takes the
session's name, a summary of what the approval is for, an optional context and the digits, and shows those. `ccst gate wait` still sends the
old arguments, which the service refuses, so no code can be approved from a phone.

The user now decides by the summary, and the service can no longer check that the words fit the calls. If the session wrote it, a
session could describe a payment as a test message.

## What Changes

- `request_approval` is sent `ref`, `digits`, `session`, `summary`, `context` and `actions`. At most 10 calls.
- The gate writes the summary from the approval lines it made itself. The session's own reason goes in `context`, marked `Session says:`.
- Six states instead of four. Only `approved` approves.
- A code typed in the conversation closes the request on the phone. A request is withdrawn when the offer no longer stands or its time is up.
- The token file has a default place. The URL and the key alone turn the service on.
- `ccst gate log --asked` lists what was sent.

**This replaces an earlier promise.** Recipients, message text and commands were never sent. The summary holds them, shortened.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/confirm-8digit-gate`: what the service is asked, who writes it, the final states, closing a request.

## Impact

- New `src/cc_session_tools/lib/approval_summary.py`; `approval_service.py`, `remote_approval.py`, `confirm_8digit.py`, `gate_ledger.py` (two
  new tables), `transcript.py`, `ccst gate wait`, `gate offer`, `gate log`, `ccst doctor`.
- The guide, README, CHANGELOG, `generate-8digit-code` skill, managed `confirm-gate` section, 7.1.0.
- A service that speaks only the old interface refuses the request. Typed codes go on working.
