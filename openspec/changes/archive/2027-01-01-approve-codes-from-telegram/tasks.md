## 1. Reading the transcript

- [x] 1.1 Strip leading `<twicc:context>` blocks and white space before the eight-digit check; tests for prefixed, surrounded and empty
- [x] 1.2 `unverified` turns for SDK prompts without origin and for background sessions; tests that they never approve and do withdraw

## 2. Offers

- [x] 2.1 Split `verify` into `classify` and the approval check, behaviour unchanged
- [x] 2.2 Refusals hold a complete offer with a fresh code; test that relaying it unchanged approves, and that a used code is refused
- [x] 2.3 `ccst gate offer` for commands and for tool calls; test that its line equals the hook's

## 3. Signed approval

- [x] 3.1 Settings, `ref`, signature check and the `answers` table; tests with real keys: wrong key, altered payload, other session,
      edited offer, declined, old, used twice, said "no" since
- [x] 3.2 `ccst gate wait`: client with a fake server; tests for approved, declined, expired, refused, unreachable, bad signature
- [x] 3.3 `CCST_GATE_TYPED_CODES=off`, failing closed
- [x] 3.4 `ccst gate log --answers`; doctor line `confirm-8digit:remote-approval`

## 4. Documentation and release

- [x] 4.1 README gate section, settings table, error table; `docs/approve-from-your-phone.md` with a check for each step
- [x] 4.2 `generate-8digit-code` skill and the managed `confirm-gate` section: offer before the first attempt
- [x] 4.3 CHANGELOG, version 6.19.0, `uv lock`
