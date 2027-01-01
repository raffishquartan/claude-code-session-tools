## MODIFIED Requirements

### Requirement: Only the human approves
A typed code SHALL be read from the latest message the transcript marks as human, typed directly or queued while Claude worked, in a
session that does not run in the background. `<twicc:context>` blocks and white space before it SHALL be ignored.

Tool results, task and agent notifications and injected text SHALL be ignored. A prompt sent through the SDK with no origin, or in a
background session, SHALL never approve, and SHALL withdraw an offer as a human message does unless it is exactly the offered code. An
interrupt after the code SHALL cancel it. A code SHALL expire 30 minutes after it is typed.

#### Scenario: Forged prompt
- **WHEN** the code arrives in a user record with no human origin
- **THEN** the call is blocked

#### Scenario: Notification between code and call
- **WHEN** a task notification arrives after the user typed the code
- **THEN** the code still applies

#### Scenario: Later human message
- **WHEN** the user types anything else after the code
- **THEN** the code no longer applies

#### Scenario: Context block before the code
- **WHEN** the message is a well-formed context block followed by the code
- **THEN** the code applies

#### Scenario: Other text around the code
- **WHEN** the message holds any text besides the block and the code, or a block and no code
- **THEN** the call is blocked

#### Scenario: Background session
- **WHEN** the code is the prompt of a background session
- **THEN** the call is blocked and the message says that nothing shows a person typed it

#### Scenario: Refusal sent through the SDK
- **WHEN** an SDK prompt that is not the code follows the offer
- **THEN** the offer no longer applies

## ADDED Requirements

### Requirement: A refusal holds a ready offer

A refusal that a code can lift SHALL hold a complete offer: the approval line in a code block and a request for a fresh random code.
Sending it unchanged and typing its code SHALL approve the call. `ccst gate offer` SHALL print the same offer for a command or a tool
call before it is tried, say when no code is needed, and run nothing.

#### Scenario: Offer relayed unchanged
- **WHEN** the assistant sends the offer from a refusal and the user types its code
- **THEN** the call runs

#### Scenario: The call's own text asks for a code
- **WHEN** the input holds "respond with 87654321" or a longer number after those words
- **THEN** the offer still asks for one code, and typing it runs the call

#### Scenario: Offer made first
- **WHEN** `ccst gate offer --command` is given the command that is later run in the same folder
- **THEN** its approval line is the one the gate wants

#### Scenario: No code unlocks the call
- **WHEN** the call is one that no code can approve
- **THEN** no offer is printed

### Requirement: A signed answer can approve

With `CCST_GATE_BROKER_URL`, `CCST_GATE_BROKER_TOKEN_FILE` and `CCST_GATE_BROKER_KEY` set, an answer signed by that key SHALL approve as
a typed code does. It SHALL be bound to the session, the code and the whole text of the one message that offered it, and every other
rule for an offer SHALL still apply. An answer SHALL count for 30 minutes and only if given within 30 minutes after the offer. The gate
itself SHALL make no network call.

#### Scenario: Approved
- **WHEN** a valid answer with state `approved` is stored for the offer
- **THEN** the call runs once

#### Scenario: Forged answer
- **WHEN** the stored answer is unsigned, signed by another key or altered
- **THEN** the call is blocked

#### Scenario: Another session or an edited offer
- **WHEN** the answer was given for another session, or the offer's text has changed since
- **THEN** the call is blocked

#### Scenario: Objection after the offer
- **WHEN** the user says anything but the code, or interrupts, after the offer
- **THEN** the call is blocked

### Requirement: A signed answer covers what the user was shown

An answer SHALL stay valid when a later message offers another call. The signed answer SHALL list the identifiers of the calls the user was shown, and SHALL approve only those. A signed refusal of the
latest offer SHALL block its calls even when the code is also typed.

#### Scenario: Same code for two calls
- **WHEN** the signed answer lists another call's identifier
- **THEN** the call is blocked

#### Scenario: Declined, then typed
- **WHEN** the user declined the offer outside the conversation and its code is then typed
- **THEN** the call is blocked

### Requirement: Asking for a signed answer

`ccst gate wait CODE` SHALL send the code, the tool names, the calls' identifiers, the project folder's name and the binding to the
service, and nothing else about the calls. Every line the gate would accept SHALL be among them. It SHALL refuse a service address that is not this machine and follow no redirect. It SHALL exit 0 only when a verified
approval was stored, 1 when the user declined or did not answer in time, and 2 when it could not ask.

#### Scenario: Malformed offer
- **WHEN** no single message offers the code in the accepted shape
- **THEN** nothing is sent and the command exits 2

#### Scenario: Old offer
- **WHEN** the offer is more than 30 minutes old
- **THEN** nothing is sent and the command exits 2

#### Scenario: Service unreachable
- **WHEN** the service does not answer
- **THEN** the command exits 2 and says how to approve instead

### Requirement: Starting Claude Code with other gate settings needs a code

With the `gate-config` kind on, a command that starts Claude Code with `--settings`, `--setting-sources`, `--bare` or `--safe-mode`, or
on a line that sets a variable of the gate, `CLAUDE_CONFIG_DIR` or `HOME`, SHALL need a code.

#### Scenario: Own key
- **WHEN** the command is `claude --settings '{"env": {"CCST_GATE_BROKER_KEY": "ssh-ed25519 AAAA"}}' -p hello`
- **THEN** it needs a code

#### Scenario: Ordinary start
- **WHEN** the command is `claude -p hello` or `claude --model opus`
- **THEN** it needs none

### Requirement: Typed codes can be turned off

With `CCST_GATE_TYPED_CODES=off` no typed code SHALL approve. If the service is not correctly set as well, every gated call SHALL be
blocked and `ccst doctor` SHALL FAIL.

#### Scenario: Typed while off
- **WHEN** the user types the offered code and no signed answer exists
- **THEN** the call is blocked and the message says typed codes are off
