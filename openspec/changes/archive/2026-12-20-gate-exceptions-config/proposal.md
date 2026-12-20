## Why

The 8-digit confirmation gate hardcodes exceptions for named tools: marker-based exemptions for
particular shopping, messaging and mail tools, with subject prefixes and a recipient check, and a
self-send exemption for one mail tool. Which tools a deployment exempts, and on what condition,
is that deployment's own policy. A public package should not ship it, in the same way it already
ships no gated-tool list (`CCST_CONFIRM_8DIGIT_GATED_TOOLS`).

## What Changes

- **BREAKING**: `src/hooks/confirm_8digit.py` ships no built-in exceptions. Every exemption comes
  from a new environment variable, `CCST_CONFIRM_8DIGIT_EXCEPTIONS`, a JSON array of rules.
- A rule names a `tool` and at least one condition: `marker` (a fresh file in the markers
  directory) and/or `self_send: true`. Optional `field_equals_env` and `field_prefix` narrow it.
- Invalid configuration fails closed: no exceptions apply, and the hook says why on stderr.
- `ccst doctor` shows the configured rules and FAILs when the value is invalid.
- README documents setup, a check and an error-to-fix table. Major release 5.0.0.

## Capabilities

### New Capabilities

- `notify/confirm-8digit-exceptions-config`: where the gate's exceptions come from, their rule
  format, and fail-closed validation.

### Modified Capabilities

None. The gated-tool list (`notify/confirm-8digit-gated-tools-config`) is unchanged.

## Impact

`src/hooks/confirm_8digit.py`, a new pure parser in
`src/cc_session_tools/lib/confirm_gate_exceptions.py`, `src/cc_session_tools/lib/doctor.py`,
README, CHANGELOG. A deployment that relied on the built-in exceptions must set the variable
before upgrading, or those calls fall through to the normal code check.
