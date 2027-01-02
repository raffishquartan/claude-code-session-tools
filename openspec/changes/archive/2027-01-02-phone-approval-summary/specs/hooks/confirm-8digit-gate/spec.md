## MODIFIED Requirements

### Requirement: A signed answer can approve

With `CCST_GATE_BROKER_URL` and `CCST_GATE_BROKER_KEY` set, and the service's token in `CCST_GATE_BROKER_TOKEN_FILE` or else in
`~/.config/ccst/ccst-gate-broker-token-file`, an answer signed by that key SHALL approve as
a typed code does. Of the signed states only `approved` SHALL approve. An answer SHALL be bound to the session, the code and the whole text of the
one message that offered it, and every other rule for an offer SHALL still apply. An answer SHALL count for 30 minutes and only if given within 30
minutes after the offer. The gate itself SHALL make no network call and wait for none.

#### Scenario: Approved
- **WHEN** a valid answer with state `approved` is stored for the offer
- **THEN** the call runs once

#### Scenario: Another final state
- **WHEN** the signed state is `declined`, `expired`, `cancelled` or `approved_via_terminal`
- **THEN** the answer approves nothing

#### Scenario: Forged answer
- **WHEN** the stored answer is unsigned, signed by another key or altered
- **THEN** the call is blocked

#### Scenario: Another session or an edited offer
- **WHEN** the answer was given for another session, or the offer's text has changed since
- **THEN** the call is blocked

#### Scenario: Objection after the offer
- **WHEN** the user says anything but the code, or interrupts, after the offer
- **THEN** the call is blocked

#### Scenario: Token alone
- **WHEN** only the token file is set
- **THEN** the service is off and doctor reports no fault

### Requirement: A signed answer covers what the user was shown

An answer SHALL stay valid when a later message offers another call. The signed answer SHALL list the identifiers of the calls the user was
asked about, and SHALL approve only those. A signed refusal of the latest offer SHALL block its calls even when the code is also typed.

#### Scenario: Same code for two calls
- **WHEN** the signed answer lists another call's identifier
- **THEN** the call is blocked

#### Scenario: Code shown in another session
- **WHEN** the code also appears in another session's transcript written in the last day
- **THEN** a signed answer for it does not approve

#### Scenario: Declined, then typed
- **WHEN** the user declined the offer outside the conversation and its code is then typed
- **THEN** the call is blocked

### Requirement: Asking for a signed answer

`ccst gate wait CODE` SHALL send the code, the session's name, a summary of the calls, the calls' identifiers and the binding to the service, and the
text of `--context` when given. Every line the gate would accept SHALL be among the calls. It SHALL refuse a service address that is not this machine
and follow no redirect. It SHALL exit 0 only when a verified approval was stored, 1 when the request ended in any other way, and 2 when it could not
ask. `ccst gate log --asked` SHALL list what was sent.

#### Scenario: Malformed offer
- **WHEN** no single message offers the code in the accepted shape
- **THEN** nothing is sent and the command exits 2

#### Scenario: Old offer
- **WHEN** the offer is more than 30 minutes old
- **THEN** nothing is sent and the command exits 2

#### Scenario: Too many calls
- **WHEN** the offer holds more than 10 calls
- **THEN** nothing is sent, and the command exits 2 and says that they cannot be approved on the phone

#### Scenario: Run again
- **WHEN** the command is run a second time for the same offer
- **THEN** it repeats the name and context of the first time, and makes all else anew

#### Scenario: Service unreachable
- **WHEN** the service does not answer
- **THEN** the command exits 2 and says how to approve instead

### Requirement: Starting Claude Code with other gate settings needs a code

With the `gate-config` kind on, a command that starts Claude Code with `--settings`, `--setting-sources`, `--bare` or `--safe-mode`, or
on a line that sets a variable of the gate, `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_SIMPLE`, `CLAUDE_CODE_SAFE_MODE`, `HOME` or `PATH`, SHALL
need a code.
So SHALL `ccst gate` on a line that sets such a variable, and code on the command line that changes the gate's records.

#### Scenario: Own key
- **WHEN** the command is `claude --settings '{"env": {"CCST_GATE_BROKER_KEY": "ssh-ed25519 AAAA"}}' -p hello`
- **THEN** it needs a code

#### Scenario: Ordinary start
- **WHEN** the command is `claude -p hello` or `claude --model opus`
- **THEN** it needs none

#### Scenario: Own records
- **WHEN** the command is `CCST_DATA_HOME=/tmp/x ccst gate wait 12345678`
- **THEN** it needs a code

#### Scenario: Reading the records
- **WHEN** code on the command line opens `gate.db` with `mode=ro`
- **THEN** it needs none

## ADDED Requirements

### Requirement: The gate writes the summary

`ccst gate wait` SHALL make the summary from calls that it classifies again when it asks, and SHALL send nothing unless each gives exactly the line in
the offer. No stored text SHALL be sent as the gate's. The gate's variables SHALL come from the user's and the managed settings files only.

#### Scenario: Line the gate did not write
- **WHEN** the offer holds a line with a real identifier and another text
- **THEN** nothing is sent and the command exits 2

#### Scenario: Stored records were changed
- **WHEN** a session writes a false call or a false summary into the gate's records
- **THEN** the phone is sent the true summary, or nothing is sent and the command exits 2

#### Scenario: Settings on the command line
- **WHEN** `CCST_DATA_HOME`, the service's address or the list of gated tools is set in the shell
- **THEN** that value is not used, and with another `HOME` nothing is sent

### Requirement: The session's words cannot pass for the gate's

The summary SHALL have at most 200 characters, put who is affected first, and show where something was cut or left out. All text from a
call, and the session's name, SHALL be in double quotes that no value can close. The context SHALL start with `Session says: `.

#### Scenario: Reason that imitates a summary
- **WHEN** `--context` is `example.send: to="b@example.com"`
- **THEN** the phone is sent it after `Session says: `, and the summary is unchanged

#### Scenario: Value that imitates a field
- **WHEN** a subject holds `| to=b@example.com`
- **THEN** the summary shows it inside the quotes of the subject, without the bar

### Requirement: A request ends with its offer

When a typed code runs a call and the service was asked about that offer, the service SHALL be told `approved_via_terminal`, without delaying the
call, and no failure of that SHALL stop it. `ccst gate wait` SHALL withdraw the request when the offer no longer stands, and when 30
minutes have passed without an answer.

#### Scenario: Typed after asking
- **WHEN** the user types the code while the phone is being asked
- **THEN** the call runs and the request on the phone is closed

#### Scenario: Service down after a typed code
- **WHEN** the service cannot be told
- **THEN** the call still runs

#### Scenario: Objection while waiting
- **WHEN** the user says something else in the conversation
- **THEN** the request is withdrawn and the command exits 1

#### Scenario: Declined first
- **WHEN** the service answers that the user had declined already
- **THEN** the refusal is kept and stops the offer's other calls
