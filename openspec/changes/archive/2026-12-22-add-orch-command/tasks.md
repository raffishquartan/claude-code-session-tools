## 1. Skill: default prompt, profile location, own-folder exclusion

- [x] 1.1 Red/green: `tests/test_weekly_orchestration_skill.py` gains `references/default-prompt.md` in the file set; pins "excluding this session's own folder" and `CLD_SESSION_DIR` (SKILL.md), `prompts/orchestration.md`, `<fill in>` as unanswered, the fall-through when every field is unfilled, and "never override" (profile.md); the default has one `<fill in>` per profile field; then edit SKILL.md step 1 and 2, `profile.md` ("Where it lives", "Asking for a missing profile" steps 2 to 3) and write `default-prompt.md` (backticked names stay shipped skills, no hyphenated non-skill words)

## 2. Shared helpers in existing code

- [x] 2.1 Red/green: `sessions.session_name_taken(project_dir, session_name)`; `ccd` uses it (existing `ccd` tests stay green); `ccd.main(..., now=...)` uses the given clock for the date prefix

## 3. Projects, names and the chooser (`lib/orch.py`)

- [x] 3.1 Red/green: `list_projects` (direct children, regex-valid, hidden and files excluded, symlink out of root and symlink to another project excluded with a reason) and `match_project` (exact, unique prefix, ambiguous, trailing slash, injection and path samples, upper case hint, close-name suggestions)
- [x] 3.2 Red/green: `choose_project` with injected reader (number, name, unique prefix, ambiguous prefix, blank/`q`/EOF cancel, three bad tries, more than ten projects, Ctrl-C)
- [x] 3.3 Red/green: no-terminal paths (stdin not a tty, stderr not a tty: list on stderr, exit 2, stdin never read); roots error exit 1; no projects exit 1

## 4. Prompt file, other profiles and `init`

- [x] 4.1 Red/green: `prompt_state` (missing, not regular, broken link, unreadable, empty, whitespace, 65536 ok, 65537 refused, symlink to readable file ok)
- [x] 4.2 Red/green: `find_other_profile` (`orchestration-profile.md`, CLAUDE.md line, line naming the prompt file itself ignored, none)
- [x] 4.3 Red/green: `init_prompt` (first write replaces `<project>` and leaves braces, exists unchanged/edited, race on exclusive create, `--force` backup name and numbered collision, symlinked `prompts` or target refused, other profile refused for new and `--force`, `init` with no or unknown project exits 2 with the list)
- [x] 4.4 Red/green: missing prompt at start (offer on a terminal: yes, no, Ctrl-C 130; no terminal exit 1 naming init; other profile refuses the offer)

## 5. Tag, message and launch

- [x] 5.1 Red/green: `pick_tag` (unsuffixed, `-2`, `-3`, empty leftover reused, limit 20 error; tag contains `orchestrat`; `rules.check_session_init` failure reported up front) with injected clock
- [x] 5.2 Red/green: `first_message` (exact constant) and `start` with injected launcher; default launcher chdirs (`monkeypatch.chdir`) and calls `ccd.main` with an autouse `ccd.launch_claude` stub; `claude` missing exits 1; real start without terminal exits 1; a `ccd` validation failure passes through with exit 1
- [x] 5.3 Red/green: `--dry-run` runs the same checks (empty prompt, missing prompt without offer, no claude, tag refused all exit 1; success with redirected stdout exits 0) and creates nothing

## 6. `status`

- [x] 6.1 Red/green: table with prompt states and the last used orchestration folder; own `CLD_SESSION_DIR` folder and empty-session scaffold skipped; older profile location shown; extra argument exits 2; no projects

## 7. Wiring

- [x] 7.1 Red/green: `cli/ccp.py`, `orch.cli` grammar (`start` default verb, reserved words, `--version`, `--help`), `ccp` in `pyproject.toml` `[project.scripts]` pointing at `cc_session_tools.cli.ccp:main` (test reads the TOML); subprocess test `python -m cc_session_tools.cli.ccp --version`
- [x] 7.2 Red/green: `ccst orch` dispatched before argparse with `ensure_synced(noun="orch", ...)` (replaced in the test, `CCST_NO_AUTO_SYNC=1` otherwise), help stub; `ccst --help` lists `orch`; `ccst orch status` output equals `ccp status`
- [x] 7.3 Red/green: `ccst doctor` CLI loop includes `ccp`

## 8. Docs

- [x] 8.1 Red/green: `tests/test_orch_docs.py` (README install line and "Other commands" line name `ccp`; command reference row `orch`; guide has a row for every `orch.ERROR_FRAGMENTS` value; guide links from README)
- [x] 8.2 `docs/orchestration-command.md` (setup steps each with a check, dry run, editing the prompt, existing profile move, `.bak`, same-day second session, cancel exit 0, no auto-sync in `ccp`, non-project folders in the list, `type ccp`, error-to-fix table); README section, contents entry, install line, "Other commands", command reference row; repo CLAUDE.md shim list; CHANGELOG `[Unreleased]`

## 9. Checks and spec sync

- [x] 9.1 Full suite twice: `CCST_NO_AUTO_SYNC=1 uv run --extra dev pytest < /dev/null` and with `CI=true`, each to its real summary line; `uv run --extra dev mypy src`
- [x] 9.2 Sync specs and archive (`openspec archive add-orch-command`); `python3 scripts/check_pii.py --require-terms`; commit

## 10. Release prep (last)

- [x] 10.1 Bump `pyproject.toml` to 5.4.0, `uv lock`, CHANGELOG `[Unreleased]` becomes `## [5.4.0] - 2026-12-22` with a fresh empty `[Unreleased]` and compare links (`[Unreleased]` to `v5.4.0...HEAD`, new `[5.4.0]: v5.3.0...v5.4.0`), README version mentions; PII check; commit `build: prepare release 5.4.0`
