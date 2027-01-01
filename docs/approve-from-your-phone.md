# Approve 8-digit codes from your phone

The confirmation gate normally wants the code typed in the conversation. With an approval service on your machine, you can answer a
message on your phone instead. The service signs each answer with a key that no session can read, and the gate checks the signature, so a
session cannot make up an answer.

Use it when:

- you drive Claude Code through a program rather than a terminal, where typed codes are refused
- you want to approve calls made by background sessions
- you want to close the gap that a prompt given on a command line counts as typed (turn typed codes off, step 5)

This is off until you set it up. CCST ships the gate's side only. You need a service that speaks the [interface](#the-services-interface)
below.

## What happens

1. Claude sends you a message in the conversation that shows exactly what will run, and a code.
2. Claude runs `ccst gate wait CODE` in the background. It asks the service, which sends the code, the tool names, the project folder's
   name and each action's identifier to your phone. Recipients, message text and commands are never sent.
3. **Read the action in the conversation.** Its line ends with an identifier such as `[#0123456789abcdef01234567]`. Check that the phone shows the same
   code **and the same identifier**, then answer on the phone. If they differ, decline.
4. Claude makes the call. The approval fits that one message, in that session, and each listed call once. It lasts 30 minutes.

Saying anything else in the conversation after the offer withdraws it. Declining on the phone also stops a code typed for that offer.

## Set it up

| Step | Do | Check |
|---|---|---|
| 1 | Create a key for the service, where sessions cannot read the private half: `ssh-keygen -t ed25519 -N "" -f approval-key`, run as the service's own user | `approval-key.pub` starts with `ssh-ed25519` |
| 2 | Give the service the private key, its phone account, and a token for CCST. Save the token in a file | the service starts |
| 3 | In the `env` block of `~/.claude/settings.json`, set the three variables below | `ccst doctor --all` shows `confirm-8digit:remote-approval` as `on` |
| 4 | Start a new session, have it make a gated call, and answer on your phone | `ccst gate log --answers` lists the answer, `ccst gate log` the call |
| 5 | Optional: set `CCST_GATE_TYPED_CODES` to `off`, so that only your phone approves | doctor says `typed codes are off` |

```json
{
  "env": {
    "CCST_GATE_BROKER_URL": "http://127.0.0.1:8765",
    "CCST_GATE_BROKER_TOKEN_FILE": "~/.config/approval-service/token",
    "CCST_GATE_BROKER_KEY": "ssh-ed25519 AAAA... "
  }
}
```

Edit this file yourself. With the `gate-config` kind of shell action on, a session needs a code to change it, or to start another
session with other settings. Keep that kind on: without it a session could put its own key there. For a firmer hold, set the same
variables in Claude Code's managed settings, which need an administrator to change and which nothing on a command line overrides.

With typed codes off and the service down, no gated call can run. Remove `CCST_GATE_TYPED_CODES` by hand to go back.

## What it does not protect against

- **Approving without comparing.** The phone shows the tool, project and identifier, not the action. The tool and project names are what
  the session says they are.
- **A session that sets out to deceive.** It can print a false line, edit a transcript or delete a stored refusal. The gate refuses a code
  that also appears in another session's transcript of the last day, so a false line there does not help, unless that transcript is edited
  too.
- **A private key that a session can read.** A service that runs as your own user, with the key in a file you own, gives less protection
  than one with its own user.
- **Anything the gate does not see.** See [What a code approves](../README.md#what-a-code-approves).

## Errors

| Message | Fix |
|---|---|
| `... not set` | set all three variables, or none |
| `CCST_GATE_BROKER_URL must be http://127.0.0.1:PORT` | the service must run on this machine; use the number, not `localhost` |
| `CCST_GATE_BROKER_KEY is not an ssh-ed25519 public key` | paste the content of the `.pub` file |
| `ssh-keygen is not installed in /usr/bin` | install OpenSSH's client tools |
| `nothing was asked: ...` | the offer would not be accepted: send a new one exactly as `ccst gate offer` prints it |
| `the service did not answer` | start the service |
| `the service answered HTTP 401` | the token file does not hold the token the service expects |
| `The answer is not signed by the key in CCST_GATE_BROKER_KEY` | the public key and the service's private key are not a pair |
| `also appears in another session` | ask again with a new offer, and do not quote the code to another session |
| `did not show the user the calls in this offer` | the service does not sign the `actions` it showed: correct the service |
| doctor: `a session can replace the service's key` | add `gate-config` to `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` |
| `No answer to code ... within 30 minutes` | ask again with a new offer |
| `was not approved within 30 minutes after the offer` | ask again; also check that the service's clock is right |

`ccst gate wait` exits 0 when approved, 1 when declined or unanswered, and 2 when it could not ask.

## The service's interface

HTTP on a loopback address, `POST /v1/actions/<action>`, `Authorization: Bearer <token>`, JSON in both directions.

| Action | Arguments | Result |
|---|---|---|
| `request_approval` | `actions` (list of identifiers, 24 hexadecimal digits each), `code`, `project`, `ref` (64 hexadecimal digits), `tools` (list of names) | `state` |
| `approval_status` | `ref`, `wait_seconds` (hold the request up to this long while pending) | `state`; once not `pending`, also `payload` and `signature` |

A request is `{"args": {...}}`, with `"idempotency_key"` (the `ref`) on `request_approval`, so that asking twice sends one message. A
reply is `{"status": "done", "result": {...}}`. Any other `status` is an error, with `{"error": {"message": "...", "retryable": false}}`.

`state` is `pending`, `approved`, `declined` or `expired`. `payload` is the exact text that was signed, a JSON object:

```json
{"actions": ["0123456789abcdef01234567"], "code": "12345678", "decided_at": "2026-05-10T12:00:30+00:00", "ref": "<the ref asked about>", "state": "approved"}
```

`signature` is what `ssh-keygen -Y sign -f approval-key -n ccst-approval` prints for that text. The service must:

- sign only after an answer from your own account, and never because a client asked
- let no client, CCST included, supply or confirm an answer
- show every identifier in `actions`, in full, beside the code, and sign exactly the list it showed
- never change what a `ref` stands for: a second request for it with other details is an error
- refuse a `code` that is not 8 digits, a `ref` or an identifier of another shape, and show `tools` and `project` as plain text, since the
  session supplies them
- limit how many requests can be open and how many can be sent in an hour, so that repeated asking cannot wear you down
- answer each `ref` once, and expire it after 30 minutes
- use `decided_at` from its own clock, with a time zone
