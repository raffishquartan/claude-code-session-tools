## Context

`ccst gate wait` runs in the session's own shell. The hook sees the full input of a call, but only at the moment it refuses it. An approval
binds to the message that offered the code: the gate runs a call only if its exact approval line is in that message.

## Goals / Non-Goals

**Goals:** the phone shows what the gate knows about the calls; the session's words cannot pass for the gate's; a typed code ends the request.

**Non-Goals:** keeping a session from talking to the service directly; showing the whole call on the phone.

## Decisions

**1. The summary is made from the gate's own lines.** When the hook refuses a call, or `ccst gate offer` is given one, the line is kept in
`gate.db` (`offered_lines`), which the `gate-config` kind protects. `ccst gate wait` finds the lines in the offer and wants each to equal the
kept one. A line with a real identifier and a false text is therefore refused before anything is sent. The line holds every field, so the
input itself is not kept. Lines are dropped after a week. Nothing is kept while the service is off.

**2. Order and cuts.** Recipients come first, then amounts, then the subject, other fields, and prose last. For a shell or file call the gate's
own `does` and `REPLACES` come first; the tool's name holds a `:` then, which no other tool's name does, so a field called `does` in another
tool's input gets no such place. The bar that separates fields is replaced in values, as are characters that look like it. Every cut shows: `...`,
`[300 chars]`, `+2 not shown`. Several calls share the 200 characters, and a short one leaves its rest to the others.

**3. The context is marked by CCST.** The service shows it as a line without a label. So CCST puts `Session says: ` before it, on one line.

**4. One request, one set of arguments.** The service refuses another request for the same `ref`. The arguments are kept in `requests` before the
first attempt and repeated by a second run, also when its `--context` differs. A request that the service refuses for good is forgotten.

**5. Closing after a typed code.** The hook marks the request closed and starts a detached process that calls `cancel_approval` with the reason
`approved_via_terminal`. The hook makes no network call and does not wait. Any failure is a line on stderr: the call is approved by then. If the
code is used before the request arrives, `ccst gate wait` sees the mark and closes the request itself. If the service answers that the user had
declined, the signed refusal is fetched and kept, so the offer's other calls stop. The call that was typed has run by then.

**6. Withdrawing.** While it waits, `ccst gate wait` looks at each round whether the offer still stands, by the gate's own rule. When not, or when 30
minutes are over, it calls `cancel_approval` without a reason. An answer that came just before the end is fetched and counts.

**7. Only `approved` approves.** `approved_via_terminal` and `cancelled` are signed too, but a client can bring them about. Of the signed
states only `declined` stops a typed code.

**8. The token file** defaults to `~/.config/ccst/ccst-gate-broker-token-file`. A token without URL and key turns nothing on.

## What remains forgeable

- **The whole request, by a session that reads the token.** It can call the service with a real `ref`, real identifiers and a false summary. The
  signed answer does not hold the summary, so the gate cannot notice. Closing this needs the service to sign the summary, or a token that
  the session's user cannot read. The guide says so.
- **The session's name and context.** Both are the session's words.
- **`gate.db` and transcripts**, by a session that gets round the `gate-config` kind. That was so before.
- **Attention.** Nine harmless calls beside one that matters leave each about 15 characters. The number of calls comes first.

## Risks / Trade-offs

- **Private text leaves the machine** through the service and a phone app. The guide, README and CHANGELOG say so; it is off by default.
- **An offer made before the update, or before the service was turned on, has no kept line.** It must be made again; the error says so.
- **Claude repeating the code in a later message withdraws the request.** The gate would refuse such an approval anyway.

## Migration Plan

Two tables are added to `gate.db` at the first use; older versions ignore them. Update the service first. Going back to 7.0.0 needs the old service.
