## 1. Gate behaviour, each with a failing test in tests/test_confirm_8digit.py first

- [x] 1.1 Enforce by default; only `warn` warns
- [x] 1.2 Malformed input and non-object `tool_input` block
- [x] 1.3 Human-origin user turns only, including queued commands; interrupts cancel; 30 minute expiry
- [x] 1.4 Approval line: recipients first, per-value cut, id; whole line outside comments; one code per offer
- [x] 1.5 `hooks/gate_ledger.py`; remove the replay walk; ledger failure blocks
- [x] 1.6 Telegram: 3 second limit, tool name only

## 2. Registration, query, docs

- [x] 2.1 Hook sync adds and removes `onFailure` on the gate entry (tests in the settings-merge and install tests); doctor FAILs when it is missing
- [x] 2.2 `ccst gate log`
- [x] 2.3 `generate-8digit-code` skill, README and gate docs
- [x] 2.4 CHANGELOG, version 6.0.0, `uv lock`
