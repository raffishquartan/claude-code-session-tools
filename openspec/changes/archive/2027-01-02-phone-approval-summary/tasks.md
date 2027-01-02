## 1. What is sent

- [x] 1.1 Summary, context and session name in `approval_summary.py`; tests for order, cuts, look-alike bars, unseen characters and ten calls
- [x] 1.2 Keep the gate's lines at a refusal and at `ccst gate offer`; refuse an offer with another line, or with more than 10 calls
- [x] 1.3 The new arguments, kept and repeated for one `ref`; `--context`; `ccst gate log --asked`

## 2. States and closing

- [x] 2.1 Six states; tests that only `approved` approves and only `declined` stops a typed code
- [x] 2.2 Close after a typed code from a detached process; tests that no failure stops the call
- [x] 2.3 Withdraw when the offer no longer stands or its time is up; fetch an answer given at the last moment

## 3. Settings, documentation and release

- [x] 3.1 Default token file; doctor line
- [x] 3.2 Guide, README, skill, managed section, CHANGELOG, 7.1.0, `uv lock`
