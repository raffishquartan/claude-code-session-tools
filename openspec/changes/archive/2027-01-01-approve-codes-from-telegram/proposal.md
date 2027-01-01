## Why

The 8-digit gate has three faults in daily use.

- **Codes typed in a program that drives Claude Code are always refused.** Such a program puts a `<twicc:context>` block before the
  user's text, and its prompts carry no `origin` in the transcript, so nothing shows that a person typed them. All 22 prompts sent
  this way in five days lacked the mark. Accepting them would also accept a prompt sent by any other program.
- **A prompt given on a command line can pass as typed.** The prompt of `claude --bg "<text>"` is recorded with a human origin. A
  session could start a background session and hand it a code nobody typed.
- **Agents try first and ask later.** The refusal gives one line of the offer and sends the agent to a skill for the code, so offers
  are often malformed or reuse a code, and the call is refused again.

## What Changes

- Leading `<twicc:context>` blocks and white space are ignored when the gate reads a code.
- A prompt with no proof of a person (sent through the SDK, or in a background session) never approves. It still withdraws an offer.
- Every refusal holds a complete offer with a fresh code the gate generated. `ccst gate offer` prints the same before a first attempt.
- **Approval outside the conversation.** An approval service on this machine can send the code to the user's phone and return a signed
  answer. `ccst gate wait CODE` asks it; the gate checks the signature. Off until three settings are present.
- `CCST_GATE_TYPED_CODES=off` makes that answer the only approval, which closes the command-line gap.
- With the `gate-config` kind on, starting Claude Code with other settings (`--settings`, `--setting-sources`, `--bare`, `--safe-mode`, or a
  gate variable set on the line) needs a code: the new session could otherwise trust a key of the first one's own.
- `ccst gate log --answers` lists the answers received; `ccst doctor` reports whether this is off, on or wrongly set.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/confirm-8digit-gate`: who can approve, what a refusal holds, signed approval, typed codes off, starting an ungated session.

## Impact

- `src/hooks/transcript.py`, `confirm_8digit.py`, `gate_ledger.py`, `approval.py`, `shell_actions.py`; new `src/hooks/remote_approval.py` and
  `src/cc_session_tools/lib/approval_service.py`; `ccst gate offer` and `gate wait`; `ccst doctor`.
- README, new `docs/approve-from-your-phone.md`, `generate-8digit-code` skill, managed `confirm-gate` section, CHANGELOG, 6.19.0.
- A code typed in a background session stops working. With the service on, those sessions can be approved from the phone.
