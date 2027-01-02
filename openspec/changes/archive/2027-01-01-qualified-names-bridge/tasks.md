## 1. Names, test first

- [x] 1.1 `Ref`, `parse`, `resolve`, `of`, `all_refs`: good and bad forms, both kinds, spelling, links, folders made later
- [x] 1.2 `:` refused in names of stores and folders; doctor check `pdata:store-names`

## 2. Commands, test first

- [x] 2.1 A test that takes every project argument from the parsers and runs all forms
- [x] 2.2 `ccst pdata` and `ccst pm`: names, the line for a bare name, refusals for repos, no folder from `sync-check` and `dump`
- [x] 2.3 `ccst doctor --repo` and `--project`, `claude-code-usage --project`
- [x] 2.4 `ccp` and `ccst orch`
- [x] 2.5 `ccmsg send` and `deliver`; delivery of every stored form, also to `ccp run`
- [x] 2.6 `ccst projects list`; `ref`, `kind` and `name` in JSON

## 3. Documentation and release

- [x] 3.1 README, orchestration guide, project records guide, `send-session-message`, `analyse-cc-usage`. The bundled
      `CLAUDE.md` section, the `pm-*` skills and the commands that hooks, doctor and messages print follow in 6.26.0
- [x] 3.2 CHANGELOG, version 6.24.0 and `uv.lock`
