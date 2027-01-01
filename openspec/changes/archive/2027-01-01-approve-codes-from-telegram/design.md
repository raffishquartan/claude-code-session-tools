## Context

The hook sees a call, reads the transcript and decides. It has 10 seconds and must fail closed. The transcript says where a prompt
came from: `origin.kind`, `promptSource` and `sessionKind`. What 21 days of transcripts show:

| Prompt | origin | promptSource | sessionKind |
|---|---|---|---|
| Typed in a terminal | human | typed | none |
| `claude "<text>"` on a command line | human | typed | none |
| Background session | human | typed | `bg` |
| Sent by a program through the SDK | none | sdk | none |
| Task notification | task-notification | system | any |

The first two rows are identical, and keys written to a terminal by a program are typing by nature. So no reading of the transcript can
fully prove a person; only an answer from outside the conversation can.

## Goals / Non-Goals

**Goals:** approve from a phone; no approval from an unproven prompt; well-formed offers the first time.

**Non-Goals:** building the service (another project does); proving who typed in a terminal; showing the action's text on the phone.

## Decisions

**1. A third kind of turn, `unverified`.** SDK prompts without an origin were ignored, so "no, stop" sent that way did not withdraw an
offer. They now count as the user's words for withdrawing and never for approving. Background prompts move from `user` to `unverified`.
One exception: an unverified prompt that is exactly the offered code does not withdraw it, because a person may both type it and answer
on the phone.

**2. The hook never uses the network.** `ccst gate wait CODE`, run by the agent in the background, asks the service and stores its
answer in `gate.db`. The hook only reads that row. A hook that waited for a person would time out.

**3. The answer is signed.** The agent can write files and start servers, so neither a row in `gate.db` nor a reply from a local address
proves anything. The service signs with a private key the agent cannot read; the gate verifies with the public key in the user's
settings, which the gate protects (`gate-config`). `ssh-keygen -Y verify` does this without a new dependency; the key format is an
ordinary `ssh-ed25519` public key. Rejected: a shared secret (the verifier could forge), a Python crypto package (a dependency for one
call in a hook that must always start). `ssh-keygen` is run from a fixed system path, not from `PATH`, and reads the key from a pipe: a
review showed that a background process could swap a temporary file before it was read.

**4. What is signed.** `{"actions", "code", "decided_at", "ref", "state"}`. `actions` are the identifiers the phone showed, which are
the ones at the end of the approval lines. The gate wants this call's among them. Without that, two sessions could offer the same code
for different calls, and the user would approve the one they were not reading. An identifier is 24 digits, since a pair of calls sharing
12 was found in seconds. A session can still print a false line with another call's identifier, so a code that appears in another recent
transcript is refused. `ref` is a SHA-256 of the session id, the code and the full text of the
message that offered it. An approval therefore fits one message in one session: editing the transcript afterwards, or using the code
elsewhere, changes `ref`.

**5. What leaves the session.** The code, the tool names, the identifiers (hashes of the calls), the project folder's name and `ref`. Never the approval line: it holds
recipients and message text. The user reads the action in the session and decides on the phone. The notice says to check there.

**6. The same offer rules.** A signed answer replaces only the typed message. One offer, the line in a code block, nothing said since,
30 minutes, one use per action: all unchanged and shared code. A signed refusal is looked for first, and stops a typed code too.

**7. Offers made by the gate.** The code comes from `secrets`. `ccst gate offer` uses the same classification as the hook, so its line
equals the one the hook will want. `verify` is split into `classify` (what the call needs) and the approval check.

**8. Typed codes off fails closed.** With `CCST_GATE_TYPED_CODES=off` and no working service, nothing can be approved until the user
edits the settings by hand; the refusal and doctor say so. The alternative, accepting typed codes again, would turn a broken setting into
a weaker gate.

**9. The service's interface** (loopback HTTP, bearer token from a file):
`POST /v1/actions/request_approval` with `{"args": {"actions", "code", "project", "ref", "tools"}, "idempotency_key": ref}`, and
`POST /v1/actions/approval_status` with `{"args": {"ref", "wait_seconds"}}`. Both answer
`{"status": "done", "result": {"state", "payload", "signature"}}`; `state` is `pending`, `approved`, `declined` or `expired`, and the last
two fields are present once it is not `pending`. Any other `status` carries `error.message`. Only loopback addresses are accepted, with
no proxy and no redirect, so a wrong setting cannot send the token elsewhere.

**10. A session with other settings needs a code.** `claude --settings` outranks the user's settings, so a session could start one whose
gate trusts its own key. That start counts as `gate-config`. Managed settings are the firm control, and the guide says so.

## Risks / Trade-offs

- **The notice does not show the action.** A user who approves without reading the session approves blindly. Mitigation: the notice
  names tools and project; the code and the identifier must match the ones shown beside the action.
- **Typed codes stay on by default**, so the command-line gap stays open until the user turns them off. The docs say so.
- **A background session attached by a person** loses typed codes. That was the user's decision.
- **`ccst gate wait` runs up to 30 minutes.** It is a background command and ends with the offer's validity.
- **The service being down** costs the phone route only; a typed code still works unless turned off.

## Migration Plan

Nothing changes on disk; one table is added to `gate.db` when first used. Roll back by removing the settings.
