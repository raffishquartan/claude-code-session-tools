## Why

Starting a weekly project orchestration session is several manual steps today: `cd` into the project,
pick a tag, run `ccd`, then type a first message that points the session at the project's
orchestration instructions and the `pm-do-project-weekly-orchestration` skill. Each project also
wants its own instructions (reading list, sources, budgets), and nothing creates or locates them.

Observed in the code (read, not run):

- `cli/ccd.py` takes no project name. It works on `Path.cwd().resolve()`, validates the tag with
  `rules.check_session_init` (under the strict root the tag must be `<project>-<label>`), prefixes
  the date itself (`session_name = f"{yyyyMMdd}-{tag}"`), creates `cc-sessions/<session_name>/{working,out}`
  and ends in `os.chdir(real_pwd)` then `os.execvpe("claude", ...)` through `launch_claude`. Everything
  after the tag is passed through to `claude` (`argparse.REMAINDER`), so `ccd <tag> "<message>"` starts
  a session whose first message is `<message>`.
- `ccd` and `ccr` are real `[project.scripts]` entry points, not shell functions. `ccr` also chdirs
  (`launch_claude_resume(..., cwd=...)`) before exec. The only shell function ccst installs is `ccl`
  (`lib/shell_install.py`). A Python process cannot change its parent shell's directory, but it does not
  need to: the `claude` child inherits the directory the entry point set, which is how `ccd` and `ccr`
  already work. After `claude` exits the user's shell is where it was.
- A refused tag is not retried: `ccd` stops with "session ... already started today" when
  `cc-sessions/<session_name>` exists and `lib/sessions.is_empty_session` says it holds user messages.
- Projects are the direct children of the strict root `CLAUDE_SESSION_TOOLS_PROJ_ROOT`
  (`lib/roots.require_proj_root`, as `lib/pdata/session_output.discover_projects_with_sessions` does);
  valid names match `rules.PROJECT_NAME_STRICT_RE`. There is no shared "list projects" helper.
- `lib/picker.pick_from_list` handles 1 to 10 labels only; there is no chooser for more.
- `ccst` subcommands are argparse nouns registered in `_build_parser()` and dispatched in `main()`.
  `ccst move-session` is dispatched before argparse (`_cmd_move_session`) and has a help-only stub
  subparser; it calls `install_sync.ensure_synced` itself. The standalone `ccd`/`ccr` do not.
- `src/cc_session_tools/skills/pm-do-project-weekly-orchestration/references/profile.md` describes the
  per-project profile (a field table, "Where it lives": a line in the project CLAUDE.md or
  `orchestration-profile.md`, "Asking for a missing profile"). It holds no prompt text; there is no
  shipped default to copy.
- The skill finds the previous orchestration as the newest `cc-sessions/` folder whose name contains
  the word `orchestrat` (SKILL.md startup step 2, pinned by `tests/test_weekly_orchestration_skill.py`).
  A tag containing only `orch` would not be found. The same convention makes the skill find its own
  session: `ccd` creates `cc-sessions/<today>-<tag>/` before `claude` starts, so the newest matching
  folder is the running session (a first run would report a gap of 0 days). The skill needs a change.
- Tests that touch what this change adds: `tests/test_readme_skill_count.py` (counts and lists
  skills only, no change here), `tests/test_weekly_orchestration_skill.py` (pins skill phrases and the
  exact set of skill files), `tests/test_shipped_skill_references.py` (a skill may name only shipped
  skills), `tests/test_cli_api_launchers.py` (the pattern for faking the launch). No test enumerates
  entry points or the README command list.
- Installed commands are listed in README.md "Install" step 1 and the "Command reference" footer.

## What Changes

- New command `ccst orch` and the installed command `ccp` (a new `[project.scripts]` entry, same code
  path, not a shell function). Grammar: `ccp [PROJECT]` starts a session (alias of `ccp start [PROJECT]`);
  `ccp init PROJECT [--force]` writes the default prompt; `ccp status` lists projects. `ccst orch ...`
  takes the same arguments.
- Start: resolve the project under the strict root, check its prompt file
  `<project>/prompts/orchestration.md`, then launch `ccd` in the project directory with the tag
  `<project>-orchestration` (a numeric suffix on a same-day collision) and a first message telling the
  session to read that file and run the skill.
- No project, or an unknown or malformed one: complain, show the numbered list of projects and let the
  user pick (by number, name or unique prefix). Without a terminal: print the list and exit 2.
- No prompt file: on a terminal offer to create the default and start; otherwise exit 1 naming
  `ccp init <project>`. A project that already has a profile in an older place (`orchestration-profile.md`
  or a CLAUDE.md line) is never offered a default: the command says where the profile is and that the
  user should move it.
- Init: writes the default prompt from a new skill reference file. An existing file is never
  overwritten; `--force` replaces it after saving the old one beside it.
- A real start needs a terminal; `--dry-run` runs the same checks as a real start; Ctrl-C exits 130.
- `ccst doctor` checks `ccp` is on `PATH`.
- Status: per project, whether a prompt exists and the last orchestration session tag.
- The weekly-orchestration skill gets a shipped default prompt (`references/default-prompt.md`);
  `references/profile.md` names `prompts/orchestration.md` as the first place the profile lives when it is
  filled in, treats `<fill in>` as unanswered, and says the file cannot override the skill's rules; and
  SKILL.md step 2 excludes the session's own folder when it looks for the previous orchestration.
- Docs: README, `docs/orchestration-command.md` (setup with a check per step, error-to-fix table),
  CHANGELOG. Release prep as the last task: 5.4.0.

Not included: changing the project's directory in the user's own shell; editing the prompt for the
user; running the orchestration; a doctor check for prompt files; any project listing beyond direct
children of the strict root.

Version effect: minor (additive), 5.4.0.

## Capabilities

### New Capabilities

- `cli/orch-command`: `ccp` / `ccst orch` (start, init, status), project resolution and chooser,
  prompt-file rules, tag and first message.

### Modified Capabilities

- `skills/pm-do-project-weekly-orchestration`: the profile's first location is the project's
  `prompts/orchestration.md`, and the skill ships a default prompt.

## Impact

- New: `src/cc_session_tools/lib/orch.py`, `src/cc_session_tools/cli/ccp.py`,
  `src/cc_session_tools/skills/pm-do-project-weekly-orchestration/references/default-prompt.md`,
  `docs/orchestration-command.md`, tests.
- Changed: `cli/ccst.py` (dispatch and help stub), `pyproject.toml` (`ccp` script, then version),
  `references/profile.md`, SKILL.md, `tests/test_weekly_orchestration_skill.py` (file set, phrases),
  `cli/ccd.py` (shared taken-session helper, optional `now`), `lib/sessions.py`, `lib/doctor.py`
  (`ccp` on `PATH`), README, repo CLAUDE.md shim list, CHANGELOG, `uv.lock`.
- Per-user data: one markdown file per project the user chooses to create; no database, so the
  data-store conventions (SQLite, WAL) do not apply. The status command is the query command.
