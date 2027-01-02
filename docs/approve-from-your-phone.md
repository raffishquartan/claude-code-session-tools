# Approve 8-digit codes from your phone

The confirmation gate normally wants the code typed in the conversation. With an approval service on your machine, you can answer a
message on your phone instead. The service signs each answer with a key that no session can read, and the gate checks the signature, so a
session cannot make up an answer.

Use it when:

- you drive Claude Code through a program rather than a terminal, where typed codes are refused
- you want to approve calls made by background sessions
- you want to close the gap that a prompt given on a command line counts as typed (turn typed codes off, step 5)

This is off until you set it up. CCST ships the gate's side only. You need a service that speaks the [interface](#the-services-interface)
below. Without one, everything else in CCST works as before.

## What happens

1. Claude sends you a message in the conversation that shows exactly what will run, and a code.
2. Claude runs `ccst gate wait CODE --context 'why'` in the background. It asks the service, which sends your phone the text below.
3. Read the summary and answer on the phone. If it ends in `...`, says `not shown`, or is not what you expect, read the full line in the
   conversation first, or decline.
4. Claude makes the call. The approval fits that one message, in that session, and each listed call once. It lasts 30 minutes.

If you type the code in the conversation instead, the request on the phone is closed. Saying anything else there after the offer withdraws
it. Declining on the phone also stops a code typed for that offer.

## What reaches your phone

| Part | Written by | Example |
|---|---|---|
| Session name | the session: its title, or else its folder's name | `"20270102-send-the-invoice"` |
| Summary, up to 200 characters | the gate, from the calls themselves | `example.send: to="someone@example.com" \| amount="20" \| subject="Invoice" \| body="Hello"` |
| Context, up to 200 characters | the session | `Session says: the invoice you asked for` |
| Code | the gate | `12345678` |

**Up to 7.0.0 recipients, message text and commands were never sent. Now the summary holds them**, shortened, so they pass through your
service and the phone app it uses. Leave this off if they must not.

How to read a summary:

- Text in double quotes comes from the call, so the session chose it. Only what is outside them is the gate's. A quote or bar inside a
  value is replaced, so a value cannot end early. The session's name is in quotes for the same reason.
- Who is affected comes first, then amounts, then the subject, then other fields, then text such as a body. A shell command starts with what
  the gate found that it does.
- `3 calls: ... || ... || ...` are several calls for the one code. At most 10 can be approved this way.
- `...` is a cut, `[300 chars]` the full length of a value, and `+2 not shown` fields that did not fit.

`ccst gate log --asked` lists what was sent.

## Set it up

You need a service first: steps 1 and 2. Then `ccst gate setup-phone` does the rest.

| Step | Do | Check |
|---|---|---|
| 1 | Create a key for the service, where sessions cannot read the private half: `ssh-keygen -t ed25519 -N "" -f approval-key`, run as the service's own user | `approval-key.pub` starts with `ssh-ed25519` |
| 2 | Give the service the private key, its phone account, and a token for CCST. Save the token in `~/.config/ccst/ccst-gate-broker-token-file`, readable by you only (`chmod 600`) | the service starts |
| 3 | In a terminal of your own, not in a session: `ccst gate setup-phone`, and answer its questions | it says `The test worked`, and `ccst doctor --all` shows `confirm-8digit:remote-approval` as `on` |
| 4 | Start a new session, have it make a gated call, and answer on your phone | `ccst gate log --answers` lists the answer, `ccst gate log` the call |
| 5 | Optional: set `CCST_GATE_TYPED_CODES` to `off`, so that only your phone approves | doctor says `typed codes are off` |

`ccst gate setup-phone`:

1. asks for the service's address and its public key (the line in `approval-key.pub`, or the path of that file), and refuses what cannot work
2. looks whether the token file is there and only you can read it. It never prints or copies the token
3. shows what it adds to the `env` block of `~/.claude/settings.json`, and asks. It adds the kind `gate-config` to `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` when that is
   not on. Nothing else in the file changes, and a copy is kept in `~/.local/share/claude/settings-backups/`
4. sends a test request to your phone. Approve or decline it: either shows that address, token and key are right. It approves nothing

Run it again to test or change the setup. `ccst upgrade` offers it until you set it up or answer `n`.

By hand, the same settings are:

```json
{
  "env": {
    "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "gate-config",
    "CCST_GATE_BROKER_URL": "http://127.0.0.1:8765",
    "CCST_GATE_BROKER_KEY": "ssh-ed25519 AAAA... "
  }
}
```

To keep the token in another file, name it in `CCST_GATE_BROKER_TOKEN_FILE`.

`ccst gate wait` takes the gate's variables only from this file and from Claude Code's managed settings, not from the shell or a project's
settings: a session can set those. That holds for `CCST_DATA_HOME` and the list of gated tools too.

Change this yourself, with the command above or an editor. The setup refuses to run in a session, in a terminal below one, and over SSH. With the
`gate-config` kind of shell action on, a session needs a code to change the file, to run the setup, to start another session with other settings, and for a
command that gives `ccst upgrade` or `ccst gate setup-phone` to any other program than one that only reads, as `uv run ccst upgrade` and
`ssh localhost ccst upgrade` do. `ccst upgrade` alone needs none: in a session it asks and offers nothing. Keep that kind on: without it a session could put its own key there. For a firmer hold, set the same
variables in Claude Code's managed settings, which need an administrator to change and which nothing on a command line overrides. Use the file
`managed-settings.json` for that: `ccst gate wait` and the setup cannot see settings that a device policy or Anthropic's server delivers. The hook gets
those, so an offer names the phone, but nothing is asked there.

With typed codes off and the service down, no gated call can run. Remove `CCST_GATE_TYPED_CODES` by hand to go back.

## What it does not protect against

- **A session that writes to the service itself.** The token is in a file that a session can read, and the signed answer does not hold the
  summary. So a session that sets out to deceive can ask about a real call with a false summary, and the gate cannot tell. For a call that matters,
  read its line in the conversation: the gate runs nothing whose exact line is not in that message.
- **Approving without reading.** A summary is short. A session can also hide a call among nine others, where each gets few characters: be
  wary of `10 calls`.
- **Believing the session's own words.** The session name and the text after `Session says:` are whatever the session wants them to be.
- **A session that changes its own records.** It can edit a transcript or delete a stored refusal, for example with a Python script, which the
  gate does not read. That does not change a summary that `ccst gate wait` sends: it classifies each call again, and sends nothing unless that
  gives the very line in the offer. The gate refuses a code that also appears in another session's transcript of the last day, unless that
  transcript is edited too.
- **A session that runs a program which the gate does not read.** A Python script in a file can write `~/.claude/settings.json`, or start the setup
  outside the session and answer its questions. Managed settings, as above, are not changed that way.
- **A private key that a session can read.** A service that runs as your own user, with the key in a file you own, gives less protection
  than one with its own user.
- **Anything the gate does not see.** See [What a code approves](../README.md#what-a-code-approves).

## Errors

| Message | Fix |
|---|---|
| `Not done: only you can set this up, in a terminal that Claude Code did not start` | open a terminal window yourself and run `ccst gate setup-phone` there. One that an editor opened from a session counts as the session's |
| `Not done: this terminal is an SSH session ...` | run it in a window on the machine itself, or write the settings above by hand |
| `Your administrator's managed settings set CCST_CONFIRM_8DIGIT_SHELL_ACTIONS without gate-config` | ask them to add `gate-config` |
| `there is no token that can be used in ...` | save the service's token there and `chmod 600` it, then run the setup again |
| `Not usable: the key is damaged or not complete` | give the whole line of the `.pub` file, or the path of that file |
| `... names ... twice`, `... is not JSON` | correct `~/.claude/settings.json` in an editor: it stays as it is until then |
| `the public key and the service's private key are not a pair` | run the setup again with the `.pub` file of the key that the service has |
| `No answer came` | the service took the request, but you did not answer within 5 minutes: look whether it can reach your phone |
| `... not set` | set both the URL and the key, or neither |
| `cannot read .../ccst-gate-broker-token-file` | save the token there, or name its file in `CCST_GATE_BROKER_TOKEN_FILE` |
| `CCST_GATE_BROKER_URL must be http://127.0.0.1:PORT` | the service must run on this machine; use the number, not `localhost` |
| `CCST_GATE_BROKER_KEY is not an ssh-ed25519 public key` | paste the content of the `.pub` file |
| `ssh-keygen is not installed in /usr/bin` | install OpenSSH's client tools |
| `nothing was asked: ...` | the offer would not be accepted: send a new one exactly as `ccst gate offer` prints it |
| `the offer holds 11 calls, and at most 10 can be approved on the phone` | make offers of 10 calls or fewer, or type the code |
| `it cannot make one of its lines again` | make the offer again and send it unchanged. Also after you turn this on, after a file that the call replaces has changed, and a day after the offer |
| `no approval service is set in ~/.claude/settings.json or a managed-settings.json file` | set the variables there; in the shell, a project, a device policy or server-managed settings they do not count |
| `HOME is not ...` | run it with your account's own home folder |
| `... is not the name of a tool` | give `ccst gate offer` the call as Claude Code would make it |
| `the user has typed code ...` | make the call: nothing needs asking |
| `the service did not answer` | start the service |
| `the service answered HTTP 401` | the token file does not hold the token the service expects |
| `the service refused the request: ...` | the service's own reason, such as a limit or arguments it does not know: see its documentation |
| `The answer is not signed by the key in CCST_GATE_BROKER_KEY` | the public key and the service's private key are not a pair |
| `also appears in another session` | ask again with a new offer, and do not quote the code to another session |
| `is for other calls than the ones in this offer` | the service does not sign the `actions` it was given: correct the service |
| `was withdrawn: ...` | you replied, or the code was repeated, after the offer: make a new offer |
| `the request on the phone was not closed` | nothing to do: the call ran, and the request expires |
| doctor: `a session can replace the service's key` | add `gate-config` to `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` |
| `No answer to code ... within 30 minutes` | ask again with a new offer |
| `was not approved within 30 minutes after the offer` | ask again; also check that the service's clock is right |

`ccst gate wait` exits 0 when approved on the phone, 1 when the request ended in any other way (declined, expired, withdrawn, or the code
was typed in the conversation), and 2 when it could not ask.

## The service's interface

HTTP on a loopback address, `POST /v1/actions/<action>`, `Authorization: Bearer <token>`, JSON in both directions.

| Action | Arguments | Result |
|---|---|---|
| `request_approval` | `ref` (64 hexadecimal digits), `digits` (the code), `session` (1-60 characters), `summary` (1-200), `context` (up to 200, left out when empty), `actions` (1-10 identifiers of 24 hexadecimal digits) | `state` |
| `approval_status` | `ref`, `wait_seconds` (hold the request up to this long while pending) | `state`; once not `pending`, also `payload` and `signature` |
| `cancel_approval` | `ref`, `reason` (`approved_via_terminal` when the code was typed in the conversation; otherwise left out) | `state`: the user's answer if that came first |

A request is `{"args": {...}}`. `request_approval` also has an `"idempotency_key"`, the `ref`, so that asking twice sends one message;
`cancel_approval` has `typed-<ref>` or `cancel-<ref>`. A reply is `{"status": "done", "result": {...}}`. Any other `status` is an
error, with `{"error": {"message": "...", "retryable": false}}`.

| `state` | Meaning | Approves? |
|---|---|---|
| `pending` | no answer yet | no |
| `approved` | the user approved | **yes, the only one** |
| `declined` | the user declined | no, and a typed code does not either |
| `expired` | 30 minutes passed | no |
| `cancelled` | the request was withdrawn | no |
| `approved_via_terminal` | CCST reported that the code was typed | no: the gate reads the typed code itself |

`payload` is the exact text that was signed, a JSON object, for every state but `pending`:

```json
{"actions": ["0123456789abcdef01234567"], "code": "12345678", "decided_at": "2026-05-10T12:00:30+00:00", "ref": "<the ref asked about>", "state": "approved"}
```

`signature` is what `ssh-keygen -Y sign -f approval-key -n ccst-approval` prints for that text. The service must:

- sign `approved` and `declined` only after an answer from your own account, and never because a client asked
- let no client, CCST included, supply or confirm an answer: `reason` records what the client says, and is no approval
- show `session`, `summary`, `context` and `digits` as plain text, each on its own line, and sign exactly the `actions` it was given
- never change what a `ref` stands for: a second request for it with other details is an error
- refuse `digits`, a `ref` or an identifier of another shape
- limit how many requests can be open and how many can be sent in an hour, so that repeated asking cannot wear you down
- answer each `ref` once, and expire it after 30 minutes
- use `decided_at` from its own clock, with a time zone
