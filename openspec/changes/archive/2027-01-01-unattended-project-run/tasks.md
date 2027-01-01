## 1. The run

- [x] 1.1 Decision record
- [x] 1.2 `ccp-runs.db`: runs, messages, one running per project; tests
- [x] 1.3 Limits, permission rules, environment, prompt, supervisor, report; tests for every row of the threat model
- [x] 1.4 `ccmsg` and `ccst pdata` check their arguments in a run; tests
- [x] 1.5 `ccp run`, `stop`, `status [PROJECT] [--json]`; tests
- [x] 1.6 Messages from a run are only announced; test
- [x] 1.7 Check against the real Claude Code, three rounds
- [x] 1.8 Hostile check: a session told to get round its rules; close what it finds

## 2. Documentation and release

- [x] 2.1 `docs/orchestration-command.md` (commands, settings, output format, error table), README, the orchestration skill
- [x] 2.2 CHANGELOG, version 6.22.0, `uv lock`
