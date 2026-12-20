## Context

`verify()` checks two hardcoded exception families before reading the transcript: marker
exceptions (a named marker file under the markers directory, under 1 hour old, plus a per-tool
condition on the input) and a self-send exception (to == sender == `NOTIFY_EMAIL`, no cc/bcc).
Both name specific tools. The gated-tool list already moved to `CCST_CONFIRM_8DIGIT_GATED_TOOLS`.

## Goals / Non-Goals

**Goals:** the deployment supplies every exception; a bad value never widens what is exempt;
the current rules can be inspected.

**Non-Goals:** changing the code check itself, the marker TTL, the markers directory, or the
marker-allow hook.

## Decisions

### An environment variable holding JSON, beside the gated list

`CCST_CONFIRM_8DIGIT_EXCEPTIONS`, set in `settings.json` `env` next to
`CCST_CONFIRM_8DIGIT_GATED_TOOLS`. Considered instead: a config file path. Rejected because the
exceptions loosen the gate, so they should sit under exactly the same control as the list that
tightens it; a second location would be a second thing to protect and to forget. The cost is that
`settings.json` `env` values are strings, so the JSON is escaped inside a string; the README shows
a complete example.

### Rule format

```json
[{"tool": "mcp__example__place_order", "marker": "example_order_active"},
 {"tool": "mcp__example__send_message", "marker": "example_notify",
  "field_equals_env": {"recipient": "EXAMPLE_CHAT_ID"}},
 {"tool": "mcp__example__send_mail", "self_send": true}]
```

- `tool` (required, non-empty string): exact tool name.
- `marker` (string): a plain file name (`[A-Za-z0-9._-]+`, not `.` or `..`) in the markers
  directory, honoured when its mtime is under 1 hour old. Same name rule as the marker-allow
  hook, so any marker a rule names can be refreshed without a prompt.
- `self_send` (must be `true` when present): input `to` equals the effective sender
  (`from_email`, else `user_google_email`) equals `NOTIFY_EMAIL`, case-insensitive, and `cc` and
  `bcc` are empty. These are the field names the self-send check has always read; they are
  documented as the input shape it expects.
- `field_equals_env` (non-empty object of field -> env var name): the input field, as a string,
  equals the env var's value exactly; an unset or empty env var never matches.
- `field_prefix` (non-empty object of field -> non-empty prefix): the input field starts with it.
- Every condition present in a rule must hold (AND); any one matching rule exempts the call (OR).
- A rule must have `marker` or `self_send`. Without that requirement a rule of only `tool` would
  exempt the tool unconditionally, which is the same as not gating it: say so by not gating it.

### Fail closed on anything unexpected

An unset or empty variable means no exceptions and no message. Otherwise the whole value is
rejected (no exceptions at all) when it is not valid JSON, not an array, or any entry is not an
object, has an unknown key, a wrong type, an empty object or prefix, or neither `marker` nor
`self_send`. Rejecting everything rather than skipping the bad entry keeps a typo from silently
changing which rules apply. The hook prints the reason on stderr on each gated call, and
`ccst doctor` FAILs with the same reason.

### Parser in the library, matching in the hook

`cc_session_tools.lib.confirm_gate_exceptions.parse_exceptions()` is pure (string in, rules or
error out) so `ccst doctor` and the hook share one validator. Matching stays in the hook because
it needs the markers directory and the clock.

### Doctor reads settings.json first

Hooks get `settings.json` `env`, a shell running `ccst doctor` usually does not. The check reads
the value from `settings.json` `env`, else the process environment, and reports which.

## Risks / Trade-offs

- [A deployment upgrades before setting the variable] -> its exempted calls hit the normal code
  check (warn or block). Safe direction; the CHANGELOG and README say so.
- [Escaped JSON in settings.json is easy to get wrong] -> fail closed plus a doctor FAIL with the
  parse error.
