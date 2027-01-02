# claude-code-session-tools (CCST)

[![PyPI](https://img.shields.io/pypi/v/claude-code-session-tools.svg)](https://pypi.org/project/claude-code-session-tools/)
[![Python](https://img.shields.io/pypi/pyversions/claude-code-session-tools.svg)](https://pypi.org/project/claude-code-session-tools/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Tools for running Claude Code at scale as your default way of working, not just a
sometimes tool.**

Claude Code on its own is a great single conversation. It is much less good at the things
that appear once you use it all day, across many projects, for weeks:

- _"Which session was that in?"_ - sessions are anonymous UUIDs in a transcript folder.
- _"Where did that draft go?"_ - files end up wherever the conversation left them.
- _"I need to tell the other session about this."_ - sessions cannot talk to each other.
- _"This should just run every week."_ - nothing runs while Claude Code is closed.
- _"Did that command it just ran do something bad?"_ - you either approve everything by hand
  or approve nothing.
- _"My CSV of records has drifted out of sync with my notes again."_ - ad hoc files do not
  scale.
- _"I'm working with GB of unstructured data, and I need multiple sessions to work on the
  files simultaneously"_ - race conditions anyone?
- _"I can't give Claude Code all this power"_ - and you definitely don't want to trust the
  LLM to enforce its own guardrails

CCST fixes each of those with small, boring, local tools. Everything is a command line
program plus a handful of Claude Code hooks and skills. There is no server, no account and
no network service. Apart from running Claude Code itself, the outbound calls it makes on its own are
looks at PyPI for a newer release (the [up-to-date notice](#up-to-date-notice) and `ccst doctor`), a
weekly look at the [published Claude model list](#model-advice-check-ccst-models), and Telegram
notifications if you opt in. `CCST_NO_UPDATE_CHECK=1` turns off the notice and the model list check. All state is SQLite under `~/.local/share/claude/`.

If you run Claude Code only a few times a week for one-off questions or just 1 or 2 coding
sessions on different code bases at the same time then you do not need this. If you run
several named sessions a day, want to resume one from three weeks ago, want sessions to
leave each other notes, and want housekeeping to just happen, CCST is the layer that makes
that sustainable.

## Contents

- [What you get](#what-you-get)
- [Install](#install)
- [Quick start](#quick-start)
- [Sessions: `ccd`, `ccr`, `ccs`](#sessions-ccd-ccr-ccs)
- [Weekly project orchestration: `ccp`](#weekly-project-orchestration-ccp)
- [Sessions talking to each other: `ccmsg`](#sessions-talking-to-each-other-ccmsg)
- [Scheduled jobs: `ccsched`](#scheduled-jobs-ccsched)
- [Safety hooks](#safety-hooks)
- [Per-project data store: `pdata`](#per-project-data-store-pdata)
- [Usage and cost analytics: `claude-code-usage`](#usage-and-cost-analytics-claude-code-usage)
- [Project records: `ccst pm`](#project-records-ccst-pm)
- [Configuration self-improvement loop: `ccst self-improvement`](#configuration-self-improvement-loop-ccst-self-improvement)
- [Bundled skills](#bundled-skills)
- [Teaching Claude the conventions: `claude-md`](#teaching-claude-the-conventions-claude-md)
- [Command reference](#command-reference)
- [Configuration](#configuration)
- [Health checks, upgrades and uninstalling](#health-checks-upgrades-and-uninstalling)
- [How it fits together](#how-it-fits-together)
- [Contributing](#contributing)

## What you get

| You want to...                                    | CCST gives you                                                                                                                 |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Find and resume past work                         | `ccd` starts a session under a name you choose, `ccr` resumes it by name fragment, `ccs` searches names, files and transcripts |
| Keep drafts and deliverables together             | A `working/` and `out/` directory per session, created for you                                                                 |
| Hand work between sessions                        | `ccmsg`: durable messages addressed to a session, a project, or "whoever picks this up"                                        |
| Run things on a schedule without a daemon         | `ccsched`: recurring jobs, caught up the next time you open Claude Code                                                        |
| Stop destructive commands                         | A hard-deny hook plus a cached, tiered (allowlist, heuristics, LLM) review of every shell command                              |
| Gate high-stakes actions                          | An 8-digit confirmation code you must type back before gated tools run                                                         |
| Track structured records per project              | `pdata`: one SQLite database per project, with typed fields, versioning and multi-machine sync                                 |
| Know what is due and where each line of work stands | `ccst pm`: workstreams, deadlines and actions per project, with an overview across all |
| See what Claude Code costs you                    | `claude-code-usage`: tokens and dollars by project, session, model, tool, MCP server, plugin                                   |
| Avoid context bloat                               | A warning hook when the context window gets large, plus `/compact-smart` and `/context-override`                               |
| Get Claude to follow these conventions unprompted | Managed, human-editable sections installed into your global `CLAUDE.md`                                                        |
| Start from sensible workflows                     | 30 bundled skills (session hygiene, `pdata` workflows, document extraction, agent patterns)                                    |
| Know it all still works                           | `ccst doctor`, a single health check across every subsystem, also run weekly by a bundled job                                  |

## Install

Requires Python 3.11 or newer, [Claude Code](https://docs.claude.com/en/docs/claude-code)
and a POSIX shell (macOS or Linux; Windows via WSL).

### 1. Install the package

```sh
uv tool install claude-code-session-tools   # recommended
# or: pipx install claude-code-session-tools
# or: pip install claude-code-session-tools
```

This puts the commands `ccd`, `ccr`, `ccdapi`, `ccrapi`, `ccs`, `ccp`, `ccmsg`, `ccsched`, `ccst`,
`claude-code-usage` and `cccs-stats` on your `PATH`.

### 2. Tell CCST where your projects live

`ccd` creates a session directory inside the project you are working in, and refuses to run
outside a configured root. Set one or both of these in your shell profile (for example
`~/.zshrc` or `~/.bashrc`). Each must point at a directory whose direct children are your
projects:

```sh
export CLAUDE_SESSION_TOOLS_REPO_ROOT="$HOME/repos"   # loose: any session name tags must not have spaces in them
export CLAUDE_SESSION_TOOLS_PROJ_ROOT="$HOME/cc"      # strict: session name tags must be <project folder name>-<label>
```

- Use `REPO_ROOT` for code repositories. Any tag works (`ccd fix-login-bug`).
- Use `PROJ_ROOT` for non-code "project" folders, where you want tags namespaced as
  `<project>-<label>` (project names are lowercase letters and digits only). `pdata` (below)
  lives under this root.

### 3. Wire CCST into Claude Code

```sh
ccst install-everything            # dry run: shows exactly what would change
ccst install-everything --apply    # does it
ccst doctor                        # health check; prints only problems (add --all to see everything)
```

`install-everything` installs:

1. the bundled **skills** (symlinked into `~/.claude/skills/`)
2. the **hooks** (merged into `~/.claude/settings.json`; existing entries you wrote are left
   alone)
3. the **`ccl` shell function**, written as `~/.shellrc.d/ccl.sh`
4. the managed **`CLAUDE.md` sections**, delimited blocks in `~/.claude/CLAUDE.md`
5. the standard **scheduled jobs**
6. the **git hooks** that keep sessions from committing on `main`, in your global hooks folder and your repositories (a commit hook you
   already have in the global folder gets one line added: **see [step 5](#5-check-the-git-hooks)**; `CCST_GIT_HOOKS=0` turns this off)
7. a block in your **global git ignore file** that names the files CCST makes in your projects (**see [step 6](#6-check-what-git-ignores)**;
   `CCST_GIT_IGNORE=0` turns this off)

then runs `ccst doctor`. It is idempotent, so it is safe to re-run.

### 4. Load the shell functions

`ccst` does not edit your `~/.zshrc` or `~/.bashrc`. Make sure your shell sources the
fragment directory (add this once if it does not already):

```sh
for f in ~/.shellrc.d/*.sh; do [ -r "$f" ] && . "$f"; done
```

Open a new terminal, `cd` into a project under one of your roots, and you are ready.

### 5. Check the git hooks

These keep Claude Code sessions from committing on `main` or `master`, also when a script makes the commit. They do not affect your own
commits. Step 3 added them to the folder your global `core.hooksPath` names, if you set one, and to the repositories directly under
`CLAUDE_SESSION_TOOLS_REPO_ROOT`. Each upgrade adds them to repositories made since.

```sh
ccst gate install-hooks            # changes nothing: lists each hook, and the lines an existing one needs
ccst gate install-hooks --apply    # adds the missing hooks, and the check to the hooks in your global folder
```

**If your global hooks folder already has a `pre-commit` hook, `ccst` adds one line to it**, because git runs one file per event. The line
goes before the first command, and a copy of the old hook is kept in `~/.local/share/claude/git-hook-backups/`. Your hook does the same work
as before. If the folder your global `core.hooksPath` names does not exist, step 3 creates it.

**You must add the line yourself**, near the top, before anything that can end the hook, in a hook that `ccst` does not edit: one in a
repository, a symbolic link, one that is not a plain `sh`, `bash`, `dash`, `ksh` or `zsh` script, or one that is not executable (make it so):

```sh
[ -z "${CLAUDECODE:-}" ] || ! command -v ccst >/dev/null || ccst gate pre-commit || exit 1
```

- If a tool deploys your global hook (a dotfile manager, a configuration repository, a script), put the line in that tool's source too.
  Otherwise the next deployment removes it, or stops because the file has changed. If it is removed, the next upgrade or
  `ccst install-everything --apply` adds it again, and `ccst doctor` WARNs until then.
- Install `ccst` 6.11.0 or later first. An older one does not know the command, so every commit by a session would be refused. The line
  given in 6.11.0 to 6.12.1 still works; this one also lets commits through when `ccst` is not installed.
- An existing `pre-merge-commit` hook is handled the same way, with the same line. An existing `pre-push` hook needs its own, which the first command prints.
- `ccst doctor` WARNs (`git:commit-hooks`) while a commit hook of yours in your global folder or in a repository's `.git/hooks` lacks
  the line, and an upgrade says so in one line. It also WARNs while one of those folders has no commit hook, for example in a repository
  you have just created: `ccst install-everything --apply` adds it. A repository without a remote does not count. A folder that one repository chose (husky's, for example) is not looked at: `ccst gate
  install-hooks` lists those.
- If you set no global `core.hooksPath`, the hooks are added to each repository instead. `ccst` does not set it, because git would then
  ignore every repository's own hooks.

**Check it**: `ccst gate install-hooks` says `installed` for `pre-commit` and `pre-merge-commit` in each folder you use. `pre-push` is added
by default only when the [gate covers `publish`](#codes-for-shell-commands), because it does nothing otherwise. Details, the opt-out for one repository and the limits are under [Codes for shell commands](#codes-for-shell-commands).

### 6. Check what git ignores

Sessions leave files in the folders they run in: notes, screenshots, record dumps, archives of moved data. They can hold private text, and `git add -A`
would stage them. Step 3 therefore put this block at the top of your **global git ignore file**, which git reads in every repository:

```gitignore
# CCST START
# Files that ccst makes for itself in projects and repos. Edits between these markers are replaced.
# To keep one in git, add it to that repository's .gitignore with a ! before it, for example !cc-sessions/
cc-sessions/
.pdata-db-dump/
.pdata-migrated/
.pdata-migration-manifest.json
.ccst-pdata-proposal.json
ccst-pdata-init-write.log
ccst-pdata-reorganize-write.log
.ccst-pdata-rehearsal-db/
.ccst-pdata-rehearsal-backups/
**/prompts/orchestration.draft.md
**/prompts/orchestration.md.*.bak
**/prompts/.orchestration.md.*.tmp
.worktrees/
# CCST END
```

- **Which file**: the one your global `core.excludesFile` names, otherwise `$XDG_CONFIG_HOME/git/ignore`, or `~/.config/git/ignore` when that variable is not set.
  git reads it without any setting. `ccst` changes no git setting.
- **Not in a repository that reads another ignore file**, for example through `[includeIf "gitdir:..."]` with a `core.excludesFile` of its own. `ccst doctor` names
  such repositories (`git:ignore` WARN). Copy the block into that file too; `ccst` does not keep it up to date there.
- **Only the block changes.** Your own lines stay as they are and win over it, because the last match counts. A copy of the old file is kept in
  `~/.local/share/claude/git-ignore-backups/`. Put lines of your own outside the block: each upgrade renews it.
- **Not ignored**, because you may want them in git: `CLAUDE.md`, `prompts/orchestration.md`, `correspondence/`, `meetings-and-calls/`, `workstreams/`
  and `workstreams-archived/`.
- **To keep one of them in one repository**, for example record dumps, add `!.pdata-db-dump/` to its `.gitignore`. Install names the folders where git
  already tracks dumps.
- **A file that git already tracks stays tracked.** `ccst doctor` WARNs (`git:ignored-but-tracked`) and says how to stop that.

**`git clean -fdX` deletes ignored files**, and `git clean -fdx` does too. That includes `cc-sessions/`, with your session notes, and `.pdata-migrated/`, which can be the only copy of
data that was never committed. List first what would go: `git clean -ndX`.

Search tools that follow git's ignore rules, such as ripgrep, leave these folders out when they search a whole repository.
Name the folder (`rg <text> cc-sessions`), or search session notes with `ccs --contents`.

| Step | Command | Check |
| --- | --- | --- |
| See what would change | `ccst git-ignore install` | prints the file and the block, and changes nothing |
| Add or renew the block | `ccst git-ignore install --apply` (`ccst install-everything --apply` does it too) | `git check-ignore -v cc-sessions/x` in a repository names your global file |
| See whether it is on | `ccst doctor --all` | the line `git:ignore` |
| Turn it off | set `CCST_GIT_IGNORE=0` in the `env` block of `~/.claude/settings.json`, or in your shell profile | `ccst install-everything` shows no "Git ignore" step |
| Remove the block | set `CCST_GIT_IGNORE=0`, then `ccst git-ignore uninstall --apply` | `git:ignore` says `off` and names no block |

| Message | Fix |
| --- | --- |
| `git:ignore` FAIL: the block is `missing`, `old` or `edited by hand` | `ccst install-everything --apply` |
| `git:ignore` WARN: `git reads another ignore file in ...` | copy the block into the file that `git -C <folder> config --show-origin core.excludesFile` names, or add `cc-sessions/` to that folder's `.gitignore` |
| `git:ignored-but-tracked` WARN, or install: a folder was `not checked` | `git -C <folder> status` says why. For `dubious ownership`, follow git's advice if you trust the folder. For a root that is not there, connect its drive or correct `CLAUDE_SESSION_TOOLS_REPO_ROOT` |
| `another ccst is changing the file (<lock file> held by live pid <pid>)` | run it again. If the message stays, look at that process with `ps -p <pid>`: when it is not a `ccst`, a crash left the lock file behind and its number now belongs to another program. You may then delete the lock file that the message names |
| `... keeps changing while ccst updates it` | wait until the other program has finished, then run `ccst git-ignore install --apply` |
| `git is too old ...` | update git to 2.26 or later |
| `core.excludesFile does not come from your global settings` | run the command again without `git -c core.excludesFile=...`, or without the `GIT_CONFIG_COUNT` setting |
| `... is a link to ..., which does not exist or cannot be reached` | restore the file the link names, or remove the link |
| `... is not a regular file`, `... cannot be read`, `... is read-only`, `... cannot be written` | repair the file or its permissions. If a tool deploys it, put the block in that tool's source, or turn this off |
| `core.excludesFile is set for the whole machine` | copy the lines you need to a file of your own and name it: `git config --global core.excludesFile ~/.config/git/ignore` |
| `core.excludesFile is empty`, or `gives the relative path` | name a file with its full path, or go back to the default: `git config --global --unset core.excludesFile` |
| `the lines ... are not one pair` | delete the marker lines and the patterns between them, then install again |
| `git does not ignore cc-sessions/ here` (`ccd`) | `ccst git-ignore install --apply`, or add `cc-sessions/` to the repository's `.gitignore`. To keep notes in git on purpose, add `!cc-sessions/`: the line then stops |

### Optional configuration

These are not needed to get started; see [Configuration](#configuration) for details.

- `CCST_CONFIRM_8DIGIT_GATED_TOOLS` - which tools require the 8-digit confirmation code.
- `CCST_CONFIRM_8DIGIT_EXCEPTIONS` - which gated calls may skip the code, and on what condition.
- `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` - push scheduled-job outcomes or other messages
  via Telegram.
- `CCST_SCREENSHOT_DIR` - where the `>lss` prompt token looks for your latest screenshot.
- `~/.config/ccst/api-keys` - Anthropic API keys for `ccdapi`/`ccrapi`.

## Quick start

```sh
cd ~/repos/myproject
ccd fix-login-bug        # new session: cc-sessions/20261015-fix-login-bug/ (today's date)
# ... work, then quit Claude Code ...

ccr login-bug            # days later: resume it by any fragment of its name
ccs --global             # list sessions across every project
ccs "rate limit" --contents --global   # search inside working/ and out/ of all sessions
ccst doctor              # is everything healthy?
```

Then, from inside any session, just ask Claude in plain language: _"leave a note for the
next session in this project saying the config file was renamed"_, or _"run
`ccst doctor --drift` every Monday morning"_, or _"send a message to
~/repos/my-other-project about ..."_. The installed skills and `CLAUDE.md` sections teach
Claude how to use `ccmsg` and `ccsched` for you.

## Sessions: `ccd`, `ccr`, `ccs`

Three commands cover starting, resuming and finding your sessions. Run them from
inside a project directory under one of your configured roots.

**`ccd <tag>`** starts a new session and scaffolds `cc-sessions/<yyyyMMdd>-<tag>/` with
empty `working/` and `out/` subdirectories. Tags use letters, digits and dashes. `--dry-run`
shows what it would do; extra arguments are passed through to `claude`.

In a project under your projects folder (`CLAUDE_SESSION_TOOLS_PROJ_ROOT`) the tag starts with the project's name, as in
`garden-plant-list` in `garden`. `ccd` offers to add a missing name. A tag that starts with the name of another project is refused, with the
tag to use if you do want that label here.

```sh
ccd fix-login-bug
# -> Claude Code, session 20261015-fix-login-bug (if today is 2026-10-15)
```

**`ccr <fragment>`** resumes a session by fuzzy name match. You do not need the exact tag or
date; if several sessions match you get an interactive picker. If a session was forked
(Ctrl-L), `ccr` helps you pick the right transcript. `--include-orphans` also finds
transcripts that have no `cc-sessions/` directory.

```sh
ccr login-bug
```

Both give the sessions of one folder one task list of Claude Code, which lasts beyond a session: `project--<name>` or `repo--<name>` in `~/.claude/tasks`, with a
short code at the end when the name has other characters than letters, digits and dashes. `ccd --dry-run <tag>` shows it as `task_list_id`. A list from before
7.0.0 gets this name at the first start with no other session open in the folder, and a copy is kept in
`~/.local/share/claude/project-db/migration-backups/task-lists/`.

**`ccs`** (and `ccl`, its shell-function wrapper) lists and searches sessions:

```sh
ccs --global                              # every session, across every project
ccs login --global                        # by name
ccs "rate limit" --contents --global      # full text in working/ and out/
ccs "stack trace" --messages              # full text of transcripts in the current project
ccs --where '(name:api OR name:web) AND NOT content:"roll back" AND msgs:>10' --global
ccs --days 30 --records csv --global      # a table: names, times, messages, tools, tokens, models
ccs --days 30 --records json --group-by path --global   # the same, summed per project
ccs --order-by active -n 5 --global       # your 5 most recently active sessions anywhere
ccs --since 2026-10-01 --emptiness exclude --json --global
```

Filters cover date ranges (`--since`, `--before`, `--days`), sessions you never typed in
(`--emptiness`), and hook-spawned review sessions (`--exclude-hooks`). `--days 0` is today. A session is empty when none of
its transcripts has a message you typed; a line that cannot be understood counts as one. Output can be JSON (`--json`) or
null-delimited for `xargs -0` (`--null`). Set `CCS_DEFAULT_GLOBAL=1` to make `--global` the default.

A text search skips files over 10 MB; `--max-file-size MB` changes that. `--workers N` sets how many searches run at once when `rg`
(ripgrep) is not installed. `--debug`, or `CCX_DEBUG=1`, prints what `ccs`, `ccd` or `ccr` is doing.

`--where` takes terms joined by `AND`, `OR`, `NOT` (in capitals) and parentheses; two terms side by side mean `AND`.

| Term | Matches when |
|------|--------------|
| `prod`, `name:prod`, `path:`, `machine:`, `model:` | the name, project folder, a machine it ran on or a model used contains the text (case-sensitive) |
| `uuid:1a2b` | the session uuid starts with it |
| `content:"roll back"` | a message (tool input and output included) or a file in `working/` or `out/` contains it |
| `msgs:>10`, `kb:<=100`, `tools:!=0`, `tokens:>=100000` | the number compares so: `>`, `>=`, `<`, `<=`, `=` (or nothing), `!=` |

The numbers are `msgs` (messages you typed, not commands), `replies`, `tools` (tool calls), `kb` (transcript size), `tokens` and its parts
`tokens_input`, `tokens_output`, `tokens_cache_creation` and `tokens_cache_read`. They come from the session's own transcript, so work
done by its subagents is not included. A session whose transcript is not on this machine has no numbers and matches none of these terms.

`--records` prints every field, one row per session; the parts of a forked session are counted together, and what they share once.
`--group-by FIELD` prints totals per value, most sessions first. `counted` says how many of the sessions had a transcript to count.
`--group-by models` puts a session that used two models in a row for that pair.

`--order-by` is `start`, `update` (or `updated`), `opened` or `active`. `-n`/`--limit N` keeps
the first N sessions in that order; in a search (a query given) it needs `--order-by opened` or
`active`, with `--where` or `--records` it works with any order. `ccl` is `ccs` for quick listing: with no `--order-by`/`--sort` it uses `active`, with no `-n`
it uses 10, and it says so on stderr each time it applies a default. A search (`ccl <query>`)
gets no defaults, and `ccl-global`/`ccl-recent` are plain shortcuts that apply none.

### `working/` and `out/`: draft, then finalise

Each session directory gets two folders:

```
cc-sessions/20261015-fix-login-bug/
├── working/        # drafts, scratch notes, WORKLOG.md, intermediate data
└── out/            # the confirmed final artefact
```

Drafts and iterations accumulate in `working/`; only the finished deliverable goes in
`out/`. Nothing on disk enforces this, but the managed `workflow` `CLAUDE.md` section
teaches Claude to do it, and `ccs --contents` and `pdata reconcile-session-output` rely on
it. The same section asks Claude to keep a `working/WORKLOG.md` (timestamped entries), and
the `worklog-guard` hook blocks a manual `/compact` while that log is stale, so a compaction
cannot silently lose your session history.

### Where subagents write

A subagent Claude dispatches gets its own folder, `agents/<tag>--<task-slug>/`, inside the
session directory, with the exact prompt in `prompt.md` and a running `WORKLOG.md`, so a
large or parallel task leaves an audit trail instead of filling the chat. This is taught by
the managed `agents` section.

### Recurring routines get a fresh session each time

A weekly review is not one long-lived session; it is a new dated session each time, sharing
a suffix so the series is easy to find:

```sh
ccd myproject-weekly-review        # -> 20261001-myproject-weekly-review
ccd myproject-weekly-review        # a week later: 20261008-myproject-weekly-review
ccs myproject-weekly-review --global   # lists every occurrence
```

### Billing a session to an API key: `ccdapi`, `ccrapi`

`ccdapi` and `ccrapi` behave like `ccd` and `ccr`, but launch Claude Code with an Anthropic
API key instead of your subscription. Pick the key with `-k <label>`, or omit `-k` to choose
from a numbered menu:

```sh
ccdapi -k work fix-login-bug
ccrapi login-bug              # prompts for which key label to use
```

Keys live in `~/.config/ccst/api-keys` (override with `CCST_API_KEYS_FILE`), one `label=key`
per line, `#` comments allowed. The file must be `chmod 600` and is parsed, not sourced.
Keep it out of `~/.claude` and your shell rc files. Start from the value-free template
`api-keys.example`, bundled under `cc_session_tools/config/`.

### Session housekeeping

- `ccst sessions list` shows what `sessions.db` knows, including the machine each session last ran on
  (`unknown` for sessions from an earlier release or added by `backfill`, until they run again). Run
  `ccst machine-identity confirm --name <name>` to give the machine a fixed name; until then its host name is used.
- `ccst sessions backfill` imports `cc-sessions/` folders that have no `sessions.db` row (older sessions, or ones synced from another machine) so `ccs`/`ccl --global` can find them. The transcript uuid comes from the transcript whose `custom-title` names the session; a folder with no transcript on this machine is listed, not guessed. Dry-run by default, `--execute` writes, `--since`/`--before YYYYMMDD` narrow it. Existing rows are never changed.
- `ccst repair sessions` fixes rows that `ccl`/`ccs --global` cannot see.
- `ccst gc report` finds orphaned data left behind by deleted sessions;
  `ccst gc prune --execute` removes it. A bundled job runs the report weekly.
- `ccst gc sweep-session-env` counts the empty `~/.claude/session-env/<uuid>/` directories
  Claude Code leaves behind for every session (even ones that still exist) that are older than
  30 days (`--older-than-days N`); `--execute` removes them. Only UUID-named, empty
  directories are touched. If it reports `failed`, a directory could not be read or removed
  (permissions, or it changed or vanished mid-run): fix the permissions or rerun it.
- Skills (below) cover deleting empty sessions, moving or renaming a session, and archiving
  hook-review sessions.

## Weekly project orchestration: `ccp`

`ccp project:<project>` (also `ccst orch project:<project>`) starts a weekly orchestration session for one project.
It changes into the project's directory and runs `ccd` there with the tag
`<project>-orchestration` and a first message telling the session to read
`<project>/prompts/orchestration.md` and run the `pm-do-project-weekly-orchestration` skill. The prompt
file is the project's orchestration profile; each project edits its own copy.

```sh
ccp init project:project-alpha     # optional: write the default prompt (never overwrites an edited one)
ccp status                 # runs under way; per project: last orchestration session, prompt state
ccp run project:project-alpha      # unattended: work through the project's waiting messages
ccp status project:project-alpha   # what waits, and how the last run went (--json for programs)
ccp stop project:project-alpha     # end the run
ccp --dry-run project:project-alpha
ccp project:project-alpha          # start; omit the name to pick from a list
```

The first session of a project reviews how the project already works and writes its orchestration prompt with you, then goes on with the orchestration.

`ccp run` starts a session in the background that handles the `ccmsg` messages waiting for the project. Nobody watches it, so it has closed rules: it
writes only in the project, and has no network, no sending tool and no MCP server. What needs you stays open as a question. One run per project at a
time, with limits on time, cost and runs per day.

A missing or unknown project name shows a numbered list to pick from. A
real start needs a terminal; `--dry-run` works anywhere. Setup with a check for each step, how a
second same-day session is named, and an error-to-fix table:
[docs/orchestration-command.md](docs/orchestration-command.md).

## Sessions talking to each other: `ccmsg`

Leave a message for a session that is not open right now. The most common use is "whoever
next works on this project", delivered automatically the next time a matching session
starts:

```sh
ccmsg send --to-project project:myproject \
  --subject "heads up: shared config file renamed" \
  --body "renamed config/settings.yaml -> config/app.yaml, update references"

# in a later session opened in the same project (also done by a SessionStart hook):
ccmsg deliver
ccmsg list
ccmsg read <id>
ccmsg claim <id> --uuid <uuid> --session <name>   # mark it handled; a description-addressed one goes to the first claim
ccmsg archive <id>    # discard a message from the live set
ccmsg unarchive <id>  # restore archived messages that were never claimed
```

Three ways to address a message:

- `--to-project project:<name>`, `repo:<name>` or a path - any session in that project or repo (by far the
  most common). A path such as `~/repos/myproject` or a folder inside it resolves to the project. A name or
  path that no folder has is rejected and nothing is stored. See [Names of projects and repos](#names-of-projects-and-repos).
- `--to-session <session name or uuid prefix>` - one specific session, for example
  `--to-session 20261015-fix-login-bug` or `--to-session 3f9c1a2b`. An ambiguous or unknown
  reference is rejected and nothing is stored.
- `--to-description "whoever is working on the billing migration"` - a free-text proposal
  that the first interested session claims.

You rarely type any of this. Tell your session _"send a message to the myproject session
about X"_ and the installed `send-session-message` skill does the rest.

What an open session does with a message depends on who sent it:

| Sent by | When the session's turn ends | With your next prompt |
| --- | --- | --- |
| Another session of the same project folder, or of a folder inside it | The session carries on and processes it, as if you had asked. At most 5 messages and one continuation per turn | Listed as work to do after your request |
| Any other session | You see a notice | Announced to you and the session |

Permission prompts, blocked actions and 8-digit codes apply as always, and a message can never supply a code. Questions the session had asked you
are repeated. A message that arrives while the session is idle waits for your next prompt. `claude -p` runs process no messages
and leave them for the project's open session. A session started in a folder inside a project, such as a worktree, gets the project's messages.

To have all messages only announced, set `CCST_PROJECT_MESSAGES` to `announce` in the `env` section of `~/.claude/settings.json`.
What this does not protect against is in [the decision record](docs/adr/adr-001-messages-between-sessions.md).

| Symptom | Cause and fix |
| --- | --- |
| A message from the same project is only announced | The sender was started outside the project folder, its transcript is gone, or `CCST_PROJECT_MESSAGES=announce` is set. `ccmsg read <id>` shows `from_uuid` |
| Nothing happens when a turn ends | `ccst hooks install --apply` adds the Stop entry; `ccst doctor` shows whether hooks are missing |
| A session went on working after its answer | It processed a message: the terminal shows `Stop hook says: [cc-messages] ...` |

## Scheduled jobs: `ccsched`

Recurring jobs without a cron daemon. They are reconciled and caught up the next time you
open Claude Code, rather than run in the background while your laptop sleeps. A catch-up
digest at session start tells you what ran, what failed, and what was skipped.

```sh
ccsched add --id nightly-lint --cadence 'daily@22:00' -- npm run lint
ccsched list           # jobs and when each is next due
ccsched status         # recent run history
ccsched show nightly-lint
ccsched run nightly-lint     # run one now
ccsched edit nightly-lint --cadence 'daily@23:00'   # change only what you name
ccsched rename nightly-lint lint                    # keeps its state and run history
ccsched sweep          # reconcile, run anything due, surface results (also automatic at session start)
```

- **Cadences**: `every:<duration>` (for example `every:6h`, `every:2w`), `daily@HH:MM`,
  `weekly:<day>@HH:MM`, `monthly:<day>@HH:MM`, and `monthly:<weekday>#<n>@HH:MM`.
- **Safe by default**: a job that fails repeatedly auto-suspends instead of failing silently
  forever (`ccsched enable`, or a successful `ccsched run`, resumes it), and `ccsched add --success-exit-codes` lets a job declare which exit codes mean
  "ran fine".
- **Notifications**: set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to also get a Telegram
  push for every job outcome, including when no session is open.
- **Bundled jobs**: CCST registers its own upkeep with `ccst ccsched-jobs install` (part of
  `install-everything`): `pdata` verification and multi-machine sync, a weekly `doctor`
  drift check, a weekly orphan report, telemetry trimming, session-output reconciliation, a
  fortnightly reminder to curate the command-review cache, a weekly sweep of hook-review
  sessions, a weekly [check that the model advice is current](#model-advice-check-ccst-models), and the two weekly self-improvement jobs (which do nothing until you run
  `ccst self-improvement init`; see
  [below](#configuration-self-improvement-loop-ccst-self-improvement)).

You can also just ask Claude: _"run this every weekday at 09:00 and tell me if it fails"_ -
the `manage-recurring-cc-jobs-using-ccsched` skill translates that into a `ccsched add`.

## Safety hooks

CCST installs hooks that sit in front of what Claude does. They are on by default after
`install-everything`.

- **`bash-hard-deny`** - every shell command passes a deny list first, with no bypass:
  deletes (`rm` and friends, including inside inline scripts), delete-by-move into temp or
  trash locations, force-deleting git branches, deleting remote branches, `gh api` with
  DELETE, `gh release delete` and `delete-asset`, `gh repo`, `secret`, `variable` and `issue delete`, GraphQL
  mutations that delete, `git push --force`, `git worktree remove --force`, `git stash clear`, `curl`, `wget`, `http` and `xh` calls that
  change or send data, `sudo`, and similar. A remote branch may be deleted in one case: the command
  is exactly `git push <remote> --delete <branch>` (or `-d`), run on its own or after one
  `cd <absolute path> &&`, or `git -C <absolute path> push <remote> --delete <branch>`, and `gh` (which
  must be installed and signed in) shows that the branch on that github.com repository has a
  pull request merged into the default branch at its current tip, is not the default branch,
  has no open pull request from or into it, and the repository is not a fork. If any of that
  cannot be checked, the command is blocked and the message says why. A long-lived branch
  (`develop`, a release branch) that was just merged passes too, so protect it on GitHub.
  A force delete of a local branch is found the same way, and so are `git update-ref -d` and `--stdin`. A remote deletion is found however the push is spelled or nested. A push fed by `xargs` is always blocked. It is not found when git
  is told to delete indirectly: an alias, a `mirror` or `prune` setting in the git config, a
  refspec or flag held wholly in a variable, a script, or `gh` and the GitHub API. Everything else is
  auto-approved so routine compound commands do not stall on prompts. Commands are parsed, so a delete verb that only appears
  in a quoted `grep` pattern, an `echo` body or a commit message is not blocked, while one
  inside `bash -c`, `$(...)`, `xargs` or `find -exec` is. A command that runs code the hook
  cannot read (`ssh`, `make`, `awk`, a variable as the command, ...) is blocked when the line
  mentions a delete anywhere, with three exact exceptions read in full: a read-only `awk`
  program (`-F`/`-v` options only, no `system`, `getline`, pipes or redirects) in a line of
  read-only commands, which include `find` that only lists and `xargs` running `stat`, `wc` or `du`; `ssh` or `make`
  in a whitelisted form whose other commands are read-only (`grep`, `git log`, `echo`, ...),
  where only the runner's own words are searched; and `CMD="..."; ... $CMD` with a literal value
  that nothing else in the line can change, checked as if written out (only in a line that names
  no delete). On zsh an unquoted
  `$CMD` is not split into words, so such a loop fails there with "command not found"; use a
  function or an array. Anything outside these shapes is treated as before. One exception to the delete rule:
  a session may delete files inside its own Claude Code scratchpad
  (`/tmp/claude-<uid>/<encoded project dir>/<session id>/scratchpad`, or under
  `CLAUDE_CODE_TMPDIR`) or anywhere strictly inside `/tmp` when every target is a literal
  path; `/tmp` itself, a session's `working/` and `out/`, and everything else stay
  protected. The hook constrains what the agent runs, not code it writes for you: a Python
  script or heredoc that only names a delete in a string or docstring is not blocked, and
  the block message says product code can still be written with Edit or Write.
  Code that a command builds or feeds itself is refused whatever it mentions (rule
  `unreadable-code`), unless the hook can read it in full: a shell or interpreter reading its
  program from a pipe, a process substitution, `coproc` or a descriptor (`curl ... | sh` included);
  a script, Makefile, git config or hook, `package.json`, Python module or library that one
  command writes and another runs, sources, includes or loads in the same line (`cp`, `mv`, `ln`,
  `tee`, `dd`, `curl -o`, archive extraction and any program naming the file count as writers;
  literal `echo`, `printf` or a `cat` heredoc count as readable, and their exact text is checked);
  a `bash -c`, `eval`, `source`, `awk` program, `ssh` command or heredoc holding a command
  substitution or a variable the line filled from one; `xargs` handing a shell its program; zsh
  glob qualifiers and expansion flags that run code (`*(e:...:)`, `${(e)X}`, `$~X`); changes to
  what a command name runs (`functions[...]`, `hash -p`, `alias x=...`, `zmodload`); and a decoder
  (`base64 -d`, `xxd -r`, `b64decode`, ...) whose output may run. `sudo`, `doas`, `su`, `pkexec`,
  `run0` and similar are found in any command position (behind `nohup`, `env`, `uv run`, inside
  `bash -c` or a git alias). `srm`, `rimraf`, `trash`, `tar --remove-files`, `rsync --delete`,
  `git clean` without `-n`, `rclone purge` and `diskutil erase*` count as deletes; git `-c` values,
  git options that run commands and variables such as `GIT_PAGER`, `EDITOR` or `PS4` are read as
  commands; about 75 wrappers (`uv run`, `conda run`, `mise exec`, `npx`, `npm exec`, `strace`, ...) are
  unwrapped. A command given to another program is checked by every rule: after `fd -x`, in options such as
  `tar --to-command`, `rsync -e` and `sort --compress-program`, and in the shell escapes of `sqlite3`, `psql`,
  `mysql`, `ed`, `vim`, `less`, `gdb`, `lldb` and GNU `sed`, given as an argument or as text in the same line. A
  delete there is refused even inside the scratchpad or `/tmp`, and so is any deletion of a remote branch. Newly refused on purpose: `curl ... | sh` installers (run them yourself, or download,
  read and then run), `git clean -fdx` (use `git clean -n` and run the real command yourself),
  `source <(...)` and `bash -c "... $(...)"` (run the inner command in its own step), and a file
  copied, generated or extracted and then run in the same line, including extract-then-build
  (`tar xzf x.tgz && cd x && ./configure`: run the extraction, look at what it wrote, then build
  in a separate command), or write the script with the Write tool. An analysis that would take
  longer than about 1.5 seconds is refused (`analysis-error`) rather than left to time out, and so is a
  script file over 10 MB, or Python over 200,000 characters
  (300,000 for all the Python in one command), or with very many f-string fields, that names a function a
  delete could use. See
  [What `bash-hard-deny` does not stop](#what-bash-hard-deny-does-not-stop) for its limits.
  Every refusal ends with a line naming the rule that fired and what triggered it, and is
  logged to telemetry (rule, command hash and trigger identifiers, never the command text):
  `ccst telemetry query --hook bash-hard-deny --decision deny --detail` lists recent refusals
  and `ccst telemetry recover <hash>` finds a refused command in its session transcript.
  **Security review.** What the rules allow, the same hook then reviews in tiers: a fast
  allowlist and command cache, read-only pre-filters and heuristics, and a model call only for
  anything unusual. When the review gives no verdict (no model, a timeout, an error, an unclear answer), Claude Code asks you
  whether the command may run. Set `CCST_REVIEW_UNAVAILABLE` to `allow` to let it run or to `block` to
  refuse it; a run with nobody to ask (`claude -p`) treats the question as a refusal. To let a `dangerous`
  verdict (or an unreadable one, or a broken review) block, set `CCST_REVIEW_BLOCK=1` in the `env` section of `~/.claude/settings.json`; the refusal
  prints the line an 8-digit code approves. Use `ccst hooks allowlist list` to see which
  scripts are pre-approved, `ccst hooks allowlist add <script>` and `remove <script>` to change that, and
  `ccst hooks allowlist verify` to find approved scripts that have changed or are gone (it then exits 1). Use the `update-command-cache` skill to curate the cache. Run
  `ccst hooks install --apply` after setting either to block, so a hook that times out blocks too.
  `ccst doctor` shows both settings as `bash-hard-deny:security-review`. Commands
  starting with `python3`, `npm`, `node` and similar are not sent to the model. With
  `CCST_ENFORCE_8DIGIT=warn` nothing blocks.

  | Symptom | Fix |
  |---------|-----|
  | `ccst hooks run: unknown hook 'bash-security-review'` | `ccst hooks install --apply` removes the old entry |
  | `[security review unavailable: ...]` | Check `claude` is on `PATH` (or `CCST_CLAUDE_BIN`) |
  | Claude Code asks about a command with "The security review could not check this command" | No rule stops it: read it and answer. To stop the questions, set `CCST_REVIEW_UNAVAILABLE=allow` |
  | A scheduled or `claude -p` run is refused commands with that text | Set `CCST_REVIEW_UNAVAILABLE=allow` for that run |
  | A safe command is called `dangerous` | Approve it with the code, or unset `CCST_REVIEW_BLOCK` |
- **`confirm-8digit`** - for tools you choose to gate, Claude must show you a fresh random
  8-digit code and you type it back in your own message before the call runs. Gate tools
  with `CCST_CONFIRM_8DIGIT_GATED_TOOLS="tool_a,tool_b"` (none are gated by default). A code
  that came from another agent or a file never counts. The author uses this to stop Claude
  Code from merging PR's without consent. A code approves only the actions shown beside it
  (see [What a code approves](#what-a-code-approves)). Nothing is exempt from the code unless you
  configure an exception (see [Confirmation gate exceptions](#confirmation-gate-exceptions)).
- **`context-window-warning`** - a non-blocking nudge toward `/compact` at 150k and 200k
  tokens. Its percentage uses the context window Claude Code reports to the hook (Claude Code
  v2.1.345 or later), falling back to ccst's model table when that figure is missing or implausible.
  Silence it for a session with `/context-override`.
- **`worklog-guard`** - blocks a manual `/compact` when the session's `WORKLOG.md` is stale.
- **`hooks-path-warning`** - warns when git will silently run no hooks (see
  [Missing git hooks folder](#missing-git-hooks-folder)).

```sh
ccst hooks install               # dry run
ccst hooks install --apply       # merge CCST's hooks into ~/.claude/settings.json
ccst hooks uninstall --apply     # remove only CCST's entries; yours are never touched
```

### What `bash-hard-deny` does not stop

The hook reads the text of each Bash command before it runs. It is a guard against mistakes, not a
sandbox. A command that is allowed has not been proved safe. Keep backups, and use a container or a
separate account for work you do not trust.

It does not stop:

- **Code it cannot see.** What a Makefile, an npm script, a program or another host does. When a
  command runs a script file (`bash x.sh`, `./x.sh`, `source x.sh`, `uv run x.py`, `bash < x.sh`), the
  hook looks in that one file for common deletes. It does not look:
  - in scripts that the file runs, or files run with `tsx`, `bun` or `deno`;
  - in a file named by a relative path in another folder after a directory change, unless the line starts
    with `cd <folder> &&` (`ls; cd build; ./x.sh` is not followed), or through a variable (`"$DIR/x.sh"`);
  - in a file spelled from the home folder (`python3 ~/x.py`), unless it is inside `bash -c`, `ssh` or
    similar. Personal and skill scripts are run this way, and some of them delete by design.
- **Some deletes in a shell script.** A delete whose every target starts with a variable
  (`trap 'rm -f "$tmp"' EXIT`) is missed unless it starts a line or follows `;`, `&` or `|`, because most
  of these remove the script's own temp file. It counts when the variable is `$HOME` or `$PWD`, a loop
  variable, or set once to fixed text. In a script the hook cannot parse, only deletes in those positions
  are found.
- **A script fetched by a tool it does not know as a copier, then run in the same command.**
  `git pull`, `git checkout`, `git clone`, `gh release download`, `aws s3 sync`, `rclone copy`,
  `docker cp`, `sftp` and `aria2c` can bring in a script, and `sort -o`, `uniq`, `xxd -r`,
  `git show --output` and `yq -i` can write one. `git pull; ./x.sh` is allowed, and so is
  `git pull; bash -c ./x.sh`, also with `ssh`, `eval`, `watch`, `trap` or `flock`. With `cp`, `scp`,
  `rsync`, `curl` or `wget` in place of `git pull`, the second form is refused. A copy made inside
  another program is missed in the same way: `tmux`, `at`, `expect`, `osascript`, `docker run`,
  inline Python (`shutil.copy`), or a command name the shell expands (`c?p`).
- **Some deletes written in a programming language.** The usual delete calls are refused in Python
  (also when imported under another name), Node, Bun, Deno, Ruby, Perl, R and Julia code given on the
  command line. Missed are a function or command name the program assembles
  (`subprocess.run(['r' + 'm', ...])`, `getattr(shutil, 'rm' + 'tree')`), delete calls from other
  packages, code run by `tsx -e`, `ts-node -e` or a versioned name such as `ruby3.2`, and Ruby, Perl,
  R or Julia script files.
- **Work split across commands.** Each Bash call is checked alone. One call can write a script, a git
  hook or a shell start-up file that a later call sets off.
- **A file named by an environment variable.** The hook does not know the value, so it cannot tell
  that `echo hi > "$OUT"; bash "$OUT"` writes a file and then runs it.
- **Some commands run by another program.** Shell commands in a file that `sqlite3`, `psql`, `ed`, `vim` or
  `sed` reads, or that another command pipes to it; programs and options that are not on the hook's lists
  (`ssh -o ProxyCommand=...`, `scp -S`, `sftp`, tar options written without a dash, as in `tar cIf`); and a
  crontab file (`crontab jobs.txt`). In a script file the hook reads, option values and shell escapes such as
  `.shell` are not checked. A delete behind a wrapper the hook does not know is missed.
- **Some moves into a temp folder.** The destination is known when it is written out, held in a variable the
  line sets once to fixed text, or `$TMPDIR`. Any other variable is not followed.
- **Losing data without deleting a file.** Overwriting or emptying a file, `git rm`,
  `git reset --hard`, `git checkout -- .`, `git restore .`, `git stash drop` and
  `git push --force-with-lease` are all allowed. Refused: `git push` with `--force`, `-f` or a `+` refspec;
  `git stash clear`; and `git worktree remove --force`, unless the worktree's absolute path, written out, is
  inside the scratchpad or `/tmp`. The same `--force` in a variable (`git push $OPTS`) is not seen.
- **Deletes elsewhere.** Containers (including ones that mount your disk), clusters, databases and
  cloud storage. For `gh`, only these are refused: `gh api` with DELETE, `gh release delete` and
  `delete-asset`, `gh repo delete`, `gh secret delete`, `gh variable delete`, `gh issue delete`, and a
  `gh api graphql` mutation with a field whose name starts `delete`. `gh label`, `cache` and `run delete`,
  `gh pr merge --delete-branch`, `gh api` with POST or PUT and other GraphQL mutations are allowed. A
  mutation in a file (`-F query=@delete.graphql`, `--input body.json`) or in a variable the line does not set
  to fixed text is not read, nor is one that reaches `gh` through `<(...)`, `xargs`, or a group or loop fed by
  a heredoc. In a query written in a `$(...)` substitution, escaped quotes inside a string can be misread.
- **Some requests that change data.** A method in a variable the line does not set to fixed text
  (`curl -X "$METHOD"`), an `http` or `xh` request that is a POST only because it sends data
  (`http example.com a=b`), options in a file or setting (`curl -K`, `wget -e`, a `gh` alias), and requests made
  by other programs or by code.
- **Git deletes set up elsewhere**, through an alias, a git setting, or a branch name in a variable, and a force
  option that reaches `xargs git branch -d` from its input.

It also refuses some harmless commands, usually because the line runs code the hook cannot read and
mentions a delete somewhere else. Run the two parts as separate commands, or create the file with the
Write tool. Python cleanup of a path worked out at run time
(`for p in Path('build').glob('*.o'): p.unlink()`) is refused too, as is inline Python that only prints
the name of a delete function (`python3 -c "print('os.remove')"`): text can be run in too many ways for the
hook to rule them out. To search for such a name, use `grep`.

### Missing git hooks folder

When git's effective `core.hooksPath` names a folder that does not exist (or a file, or is
empty), git runs **no hooks at all**, including a machine-wide secret scanner, and says nothing.
CCST warns about this in any repository:

- at the start of a Claude Code session in the repository;
- when Claude runs `git commit` or `git push` through Bash. It warns and never blocks: you see
  the message at once, and Claude reads it with the command's result, so that command has
  already run;
- in `ccst doctor` (`git:hooks-path`), for the directory you run it in. Outside a repository it
  checks an absolute global or system value only.

An unset `core.hooksPath` is not a warning. git itself resolves the value, so include files, every
config scope and `~` apply, and a relative path resolves against the top of the working tree.

Set it up and check each step:

| Step                          | Check                                                                                                     |
| ----------------------------- | --------------------------------------------------------------------------------------------------------- |
| `ccst hooks install --apply`  | `ccst doctor --all` shows `hook:hooks-path-warning: registered`                                            |
| check the current repository  | `ccst doctor --all` shows `git:hooks-path`; `git config --show-origin --get core.hooksPath` prints the value |
| see the warning (optional)    | in a throwaway repository run `git config core.hooksPath /nonexistent`, then `ccst doctor`; it WARNs        |

| Message                                              | Fix                                                                                                   |
| ---------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `... names <path>, which does not exist`             | restore the folder (rerun whatever set it up), or run the `git config --file ... --unset` it prints   |
| `... names <path>, which is not a folder`            | point `core.hooksPath` at a folder, or unset it. `/dev/null` disables hooks and is reported too; `ccst doctor --mute git:hooks-path` silences `ccst doctor`, not this warning |
| `... is set to an empty value`                       | run the `--unset` it prints                                                                           |
| `ccst hooks-path-warning: could not check ...`       | run `git config --get core.hooksPath` in that repository and fix the error git reports                 |

Followed when Claude runs a command: `cd` (within its subshell), `git -C`, `--git-dir`,
`--work-tree`, `-c core.hooksPath=` and the wrappers `command`, `env`, `exec`, `nice`, `nohup`,
`sudo`, `time`, `timeout` and `gtimeout`. Under `sudo` the configuration is still read as you.

Not covered when Claude runs a command: git aliases, shell functions, scripts, `bash -c`, `eval`,
`xargs`, `env -S`, `sudo -i`, other wrappers (such as `setsid`, `stdbuf`, `ionice` or
`find -exec`), `pushd`, `GIT_*` environment variables, a directory the shell computes (`cd "$DIR"`), a
repository created earlier in the same command, and other subcommands that run hooks (`merge`,
`rebase`, `checkout`). Commits you make yourself outside Claude Code are not warned about.

### Confirmation gate exceptions

CCST exempts no gated call from the code by default. To let a skill run a gated tool without
a code, for example while it holds a short-lived marker file, list the exceptions in
`CCST_CONFIRM_8DIGIT_EXCEPTIONS`, a JSON array set in `~/.claude/settings.json` `env` next to
`CCST_CONFIRM_8DIGIT_GATED_TOOLS`. Values in `env` are strings, so the JSON is escaped:

```json
{
  "env": {
    "CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__place_order,mcp__example__send_mail",
    "CCST_CONFIRM_8DIGIT_EXCEPTIONS": "[{\"tool\": \"mcp__example__place_order\", \"marker\": \"example_order_active\"}, {\"tool\": \"mcp__example__send_mail\", \"marker\": \"example_report\", \"field_prefix\": {\"subject\": \"[Report] \"}}, {\"tool\": \"mcp__example__send_mail\", \"self_send\": true}]"
  }
}
```

Each rule has these keys. Every condition a rule states must hold; any one matching rule
exempts the call.

| Key                | Required                     | Meaning                                                                                                       |
| ------------------ | ---------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `tool`             | yes                          | exact tool name                                                                                               |
| `marker`           | this or `self_send`          | a file of that name in the markers directory (`~/.cache/claude/markers/`, or `CCST_MARKERS_DIR`), under 1 hour old |
| `self_send`        | this or `marker`             | `true`: the input's `to` and sender (`from_email`, else `user_google_email`) both equal `NOTIFY_EMAIL`, no `cc`/`bcc`. Gmail-shaped tools only: any input key other than `to`, `cc`, `bcc`, `from_email`, `from_name`, `user_google_email`, `subject`, `body`, `body_format`, `thread_id`, `in_reply_to`, `references`, `attachments` and `include_signature`, or a recipient that is not a single plain string, means no exemption |
| `field_equals_env` | no                           | `{"field": "ENV_NAME"}`: the input field equals that variable, which must be set                             |
| `field_prefix`     | no                           | `{"field": "prefix"}`: the input field starts with the prefix                                                 |

A skill refreshes its marker with `touch ~/.cache/claude/markers/<name>`, which the
`marker-allow` hook approves without a prompt.

**What a marker does not prove.** A marker shows only that something touched the file in the
last hour. Because `marker-allow` approves that `touch` without a prompt, Claude can create the
marker itself, so a marker is not your consent. A marker-only rule exempts the tool for an hour
whenever any skill, or Claude on its own, decides to touch the file. Narrow every marker rule
with `field_prefix` or `field_equals_env` wherever the tool's input allows it, and do not use a
marker rule for a tool whose every call you want to approve yourself.

**Check it**: `ccst doctor --all` shows a `confirm-8digit:gated-tools` line listing every tool that needs a code
(FAIL when the value in `settings.json` is not a string), and a `confirm-8digit:exceptions` line listing every rule,
FAILs with the reason when the value is invalid, and WARNs when a rule names a tool that is not
in `CCST_CONFIRM_8DIGIT_GATED_TOOLS` (such a rule never applies). An invalid value applies no
exceptions at all (fail closed), and each gated call prints the reason. In block mode
(the default) any unexpected error inside the hook also blocks the call. Doctor
reads both variables from `~/.claude/settings.json` `env`, else its own shell; a value set only
in `settings.local.json`, project or managed settings is applied by Claude Code but not seen by
doctor.

| Message                                                            | Fix                                                                                     |
| ------------------------------------------------------------------ | --------------------------------------------------------------------------------------- |
| `... is invalid (not valid JSON: ...)`                             | check the escaping: every `"` inside the string is `\"`                                 |
| `... is invalid (must be a JSON array of rule objects)`            | wrap the rules in `[ ... ]`, even a single rule                                         |
| `... entry N has unknown key(s) ...`                               | remove or correct the key; only the five keys above are accepted                        |
| `... entry N needs "marker" or "self_send" ...`                    | add a condition; to exempt a tool always, remove it from `CCST_CONFIRM_8DIGIT_GATED_TOOLS` |
| `... entry N "marker" must be a plain file name ...`               | use a bare name (letters, digits, `.`, `_`, `-`), not a path                            |
| `... is invalid (... must be ...)` for a key set to `null`         | remove the key; `null` is never read as "absent"                                        |

### What a code approves

When the gate blocks a call it prints an approval line naming the tool, every input value and an
identifier of the exact input. Only prose (a message body, content or description) is shortened, showing its start, length and end. Claude shows that line in a code block with a new code; you type the code. The call then runs
once. The refusal holds the whole message for Claude to send, with a fresh code. To ask before the first attempt, Claude prints the
same with `ccst gate offer --command '<the command>'`, or `--call-file` for a tool call (also for `Bash` when it is itself on the gated list, since
the line then covers every input). A code is refused when:

- the line is missing, edited or not in a code block that starts at the left margin
- outside code blocks the message holds `<`, `]:`, an indented fence or another eight-digit number, or it holds control or invisible characters
- you replied, interrupted or refused a call between the offer and the code
- the message offers two codes, or the code was offered in an earlier message too
- your reply is anything but the eight digits, or you typed something else, interrupted or refused a call afterwards
- more than 30 minutes passed between the offer and your reply, or between your reply and the call
- the code has already run that exact call, in any session or subagent (`ccst gate log` lists uses)

Only messages the transcript marks as yours count. Three kinds of prompt look different from what you may expect:

| Prompt | Does a code in it approve? |
|---|---|
| typed in a terminal session, also after a `<twicc:context>` block | yes |
| sent by a program that drives Claude Code through the SDK | no: nothing in the transcript shows that a person typed it |
| in a background session (`claude --bg`), typed or given on the command line | no: the two are recorded alike |
| given on the command line of an ordinary session (`claude "<text>"`), or typed into its terminal by a program | **yes**: Claude Code records it as typed |

The last row means a session could approve its own calls through another session. To close that, and to approve calls made in the
second and third rows, have codes approved outside the conversation: [docs/approve-from-your-phone.md](docs/approve-from-your-phone.md).
With an approval service of your own, `ccst gate setup-phone` in a terminal sets that up and tests it.
Your phone then gets the session's name, a summary of the calls that the gate writes (with recipients and the start of texts), the
session's reason and the code; `ccst gate log --asked` lists what was sent.

**Checking it stays that way.** List the actions that must need a code in `~/.config/ccst/gate-required.json`
(or the file named by `CCST_GATE_REQUIRED_FILE`), then run `ccst gate verify`:

```json
[{"name": "send mail", "tool_name": "mcp__example__send", "tool_input": {"to": "a@example.com"}}]
```

Each action is passed to the installed hook with your user settings and no code, with every exception marker fresh. It FAILs if the
call would run, if the registration was weakened, or if a project's settings change the gate. A bundled job runs it daily. Use a
recipient that is not yourself, or the self-send exception applies.

**Failing closed.** The gate enforces unless `CCST_ENFORCE_8DIGIT=warn`. While a tool is gated and enforced,
`ccst hooks install --apply` sets `onFailure: "block"` on its registration (Claude Code 2.1.295 or later), so a gate that times
out or cannot start stops the call. Run that command after changing the gated list or the mode; `ccst doctor` FAILs
`confirm-8digit:on-failure` until you do.

| Error | Fix |
|-------|-----|
| `the offer does not hold this call's approval line` | Claude shows the printed line unchanged, in a code block, with a new code |
| `has already run this exact call` | Ask for a new code |
| `the code was typed more than 30 minutes ago` | Ask for a new code |
| `transcript not found` | Run from a real Claude Code session |
| `nothing shows that a person typed the code` | Type it in a terminal session, or [approve from your phone](docs/approve-from-your-phone.md) |
| `typed codes are off` | Approve from your phone, or remove `CCST_GATE_TYPED_CODES` from `~/.claude/settings.json` |
| Every tool call is blocked | `ccst` cannot run: from a terminal, remove `onFailure` from the `confirm-8digit` entry in `~/.claude/settings.json`, then reinstall |
| WARN `rule(s) for a tool not in CCST_CONFIRM_8DIGIT_GATED_TOOLS`   | correct the tool name in the rule, or add the tool to the gated list                    |
| a call you expected to be exempt still asks for a code             | `ccst doctor --all` to see the rules; check the marker is under 1 hour old and the tool name matches exactly |

#### Codes for shell commands

Set `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` in the `env` block of `~/.claude/settings.json` to the kinds of action that need a code,
comma-separated, then run `ccst hooks install --apply`. None is on by default. A name that is not a kind turns every kind on.

| Kind | Needs a code |
|------|--------------|
| `publish` | a push to a protected branch or of a tag; `git push --all`/`--tags`; a push whose destination cannot be worked out; `gh pr merge`, `gh release create/edit/upload`, `gh workflow run` of a workflow named like a release, `gh repo create --push`, `gh repo sync <repo>`, GitHub API merge, ref, release and content changes; `uv`/`npm`/`pnpm`/`yarn`/`cargo`/`poetry publish`, `twine upload` (also as `python -m`), `gem push`, `docker push`; `make`/`just`/`npm run`/`yarn`/`pnpm` targets named `release`, `publish` or `deploy` |
| `cloud-delete` | `aws` delete, terminate, purge and deregister operations, `s3 rm`/`rb`/`mv`/`sync --delete`; `gcloud`/`az` delete; `gsutil rm`; `bq rm`; `cdk`/`pulumi destroy`; `sam delete`; `serverless remove` |
| `sharing` | making a repository public, creating any gist (a secret one is readable by whoever has its address); collaborators, branch protection, rulesets and keys through the GitHub API; bucket policies and ACLs, presigned links, resource shares, IAM, key and security group grants |
| `terraform` | refused outright: `terraform`/`tofu`/`terragrunt` `apply`, `destroy` and `test` (see below). A code for: state and workspace removal, `import`, `taint`, `refresh`, `force-unlock`, `ccst tf apply`, `cdktf deploy`, `pulumi up`, `make`/`npm` targets and workflows named for apply or destroy |
| `overwrite` | replacing or discarding content git cannot restore (see below) |
| `gate-config` | writing, moving or removing Claude Code settings (user or project) or hooks, `~/.config/git/hooks`, the required list or the ledger; writing the ledger with `sqlite3`; replacing or removing this package; changing `core.hooksPath` or pushing with `--no-verify`; starting Claude Code with other settings (`--settings`, `--setting-sources`, `--bare`, `--safe-mode`, or a gate variable or `PATH` set on the line) |

Protected branches are `main` and `master`, or the comma-separated `CCST_GATE_PROTECTED_BRANCHES`.

**Letting branches move without a code.** Set `CCST_GATE_BRANCH_PUSHES=free` to keep codes for tags, releases and
publications but not for ordinary work on a branch: a push to a protected branch, `gh pr merge`, `gh repo sync` and GitHub API
merges and file commits then run. A force push or deletion of a protected branch still needs a code, as do `gh pr merge
--admin` and a push whose refs or folder cannot be known, and the push hook below follows the same setting. It covers shell
commands only: an MCP merge or push tool named in `CCST_CONFIRM_8DIGIT_GATED_TOOLS` still needs its code. Any other value means `code`; `ccst doctor --all`
shows which is in force.

`Bash` and `Monitor` commands
are read, including nested shells, wrappers, aliases, shell script files and `ccsched add --command`; `gate-config` also covers
`Write`, `Edit` and `NotebookEdit`. The approval line shows what the command does, the command and its folder.

**Check it**: `ccst doctor --all` shows `confirm-8digit:shell-actions` with the kinds that are on. Add a case such as
`{"name": "push a tag", "tool_name": "Bash", "tool_input": {"command": "git push origin v1.0.0"}}` to the required list and run
`ccst gate verify`. Name what is pushed in such cases: a bare `git push` is blocked there only because there is no repository.

**What it does not stop.** The gate reads command text, so it catches mistakes, not a determined program: a script in another
language, or a tool not listed above, can still act. MCP tools that do the same things (pushing files, merging, sharing, deleting)
are not recognised: list them in `CCST_CONFIRM_8DIGIT_GATED_TOOLS`. Only rules on the server (branch protection, rulesets) hold
against whoever has the access token.

**Applying Terraform.** With `terraform` on, a session changes infrastructure in three steps:

```sh
terraform plan -out=x.tfplan
ccst tf review x.tfplan      # what it creates, updates, destroys and replaces, and the apply line
ccst tf apply x.tfplan ...   # that line, on its own; it asks for a code
```

A session cannot apply a plan that destroys, replaces or forgets data stores, buckets, keys, secrets, queues, zones,
registries, user identities or containers of other resources; that removes more than 20 resources; or that runs provisioners
or provider actions. Run those in your own terminal. Add types with `CCST_TF_PROTECTED_TYPES` (comma-separated).
In-place updates that lose data are only counted. `tofu` is chosen with `--program tofu`.

The only firm control is what the session's cloud credentials allow. Give sessions a read-only profile (for AWS, a role
with the `ReadOnlyAccess` policy, set as `AWS_PROFILE` in the `env` block of the settings), keep write credentials for
your own terminal, and check with `aws sts get-caller-identity` from a session. A guarded apply then needs you to
give it write access for that run.

**Replacing files.** With `overwrite` on, a code is needed to replace the content of a file that is not in git, is
ignored, has uncommitted changes or is hidden from `git status`. The approval line starts with `REPLACES=` and names the
files. It covers `Write`; `>` redirections, `tee`, `cp`, `mv`, `rsync`, `install`, `ln -f`, `truncate`, `dd`, `sort -o`,
`curl -o`, `wget -O`, literal writes in inline Python; and `git restore`, `checkout`, `reset --hard`, `clean -f`,
`switch -f` and `rm -f`.

No code is needed for: a file committed and unchanged; a file the session created (even if you edit it later, and
recorded before the command runs, so also if that command then fails); content
the session's `Write` or `Edit` last left; identical content; partial edits and appends; temporary folders. Saving a copy, `git stash` or `git commit` earlier
on the same line does not count: run them first, as their own command. It does not
see what a program writes for itself, `tar`, `unzip`, `git stash drop`, or a path computed when the command runs.

**Git hooks (on by default).** An existing `pre-commit` hook in your global folder gets a line added; one in a repository needs it from you: see [Install](#5-check-the-git-hooks). The gate reads the text of a command. Git hooks also catch what a script or another program
does. They act only on work done by Claude Code sessions; your own commits and pushes are not affected.

- `pre-commit` and `pre-merge-commit` refuse a session's commit on a protected branch (`CCST_GATE_PROTECTED_BRANCHES`, by default
  `main` and `master`). Not refused: a repository without a remote, its first commit, a detached `HEAD`.
- `pre-push` refuses a push to a protected branch or tag unless a publish action was approved for that session and repository
  in the last 30 minutes. It does nothing unless the gate covers `publish`.

| Step | Command | Check |
|------|---------|-------|
| See what would change | `ccst gate install-hooks` | it lists each hooks folder; nothing is written |
| Add the missing hooks, and the check to those in your global folder | `ccst gate install-hooks --apply` | the same command without `--apply` says `installed` |
| Add the check to a hook it reports as `yours, not changed`, or to a folder one repository chose with `core.hooksPath` | the output names the file and the lines | as above |
| Stop `ccst install-everything` and upgrades from adding them | set `CCST_GIT_HOOKS=0` in the `env` block of `~/.claude/settings.json`, or in your shell profile | `ccst install-everything` shows no "Git hooks" step |
| Let sessions commit on `main` in one repository | `git config ccst.allowProtectedCommits true` in it | `git config --get ccst.allowProtectedCommits`; undo with `git config --unset ccst.allowProtectedCommits` |
| Remove them | set `CCST_GIT_HOOKS=0` as above, then `ccst gate uninstall-hooks --apply` | hooks you wrote or edited are kept, without the line `ccst` added |

It covers the repositories directly under `CLAUDE_SESSION_TOOLS_REPO_ROOT`, in their own `.git/hooks`. If your global git configuration
sets `core.hooksPath` to one folder, git uses that folder instead, so the hooks are added there: they act in every repository that does
not set its own, new ones included. A folder that one repository chose is never written to; if a tool generates the hooks there (husky,
lefthook), add the check through that tool. If a tool manages your shared folder (a dotfile manager), add the line for an existing hook
in that tool's copy too. A tool that adds its own `pre-push` hook (Git LFS does) may refuse when one
exists, so run its installer first. Run `uninstall-hooks` before you change the global `core.hooksPath`: it looks only in the current folder.

This prevents mistakes and is not a firm control: git runs no commit hook for a clean `cherry-pick` or `revert`, or for `rebase`, `am`,
`reset` and a fast-forward, `--no-verify` skips it, and a session could set the opt-out. Branch protection on the server is the firm control.

| Error | Fix |
|-------|-----|
| `No code unlocks this` for Terraform | Claude plans to a file, runs `ccst tf review`, then the printed `ccst tf apply` line |
| `the plan removes protected resources` | run `terraform apply` yourself |
| `no code has been used for this plan` | Claude runs the `ccst tf apply` line as a command of its own |
| `has changed since it was reviewed` or `more than 24 hours old` | make and review the plan again |
| `a session must not commit on main` | Claude runs `git switch -c <type>/<name>`, which keeps the changes, and commits there |
| `ccst: not found` or `invalid choice: 'pre-commit'` when a session commits or pushes | reinstall or upgrade `ccst`, or remove the hook |
| `ccst doctor` WARNs `git:commit-hooks` | `ccst install-everything --apply` adds missing hooks, and the check to hooks in your global folder; `ccst gate install-hooks` prints the line for any other; `ccst doctor --mute git:commit-hooks --repo repo:NAME` if that repository's hook makes the check some other way |
| `push to ... has no approval for this repository` | Claude runs `git push` as its own command and asks for the code |
| `APPROVE Bash:unclassified` | The gate failed to read the command; a code still approves it. Report the command |

### Other hooks

These keep the rest of CCST working without any action from you:

- `session-tag` - tells Claude the session tag and directory when launched via `ccd`/`ccr`.
- `after-response` - records last-activity time for `ccs --order-by active`.
- `messaging-deliver` - delivers `ccmsg` messages at session start, with each prompt and at the end of a turn
  (see [Sessions talking to each other](#sessions-talking-to-each-other-ccmsg)).
- `catchup` - catches up missed scheduled jobs and shows the digest.
- `pdata-sync` - syncs `pdata` databases across your machines (see below).
- `pending-migration` - surfaces unfinished data migrations.
- `pm-task-redirect` - refuses `TaskCreate` in a project that has adopted the
  [record standard](#project-records-ccst-pm).
- `pm-due-digest` - shows the project's overdue and due-soon items (see [below](#project-records-ccst-pm)).
- `correspondence-mirror` - in a project with a `correspondence/` folder, when you have installed a mirror skill
  (`mirror-project-*`), asks a starting session to mirror what has arrived and to tell you about it, one
  session per project an hour. Turn it off with `CCST_CORRESPONDENCE_MIRROR=off` in the `env` block of
  `~/.claude/settings.json`. See [what happens without asking](docs/project-management.md#what-happens-without-asking).
- `self-improvement-nudge` - asks for a periodic configuration review when one is due (see
  [below](#configuration-self-improvement-loop-ccst-self-improvement)).
- `last-screenshot` - type `>lss` in a prompt and Claude gets the path of your newest
  screenshot (set `CCST_SCREENSHOT_DIR`; several directories may be separated by `:`). In a
  `ccd`/`ccr` session the screenshot is also copied to the session's `working/` folder as
  `lss-MESG<N>-<original name>`, so it is still there after you clear your screenshots. N is the number
  of the reply to your message: `>lss` sent after `RESP4` gives `lss-MESG5-...`. That needs replies that start with a line
  of 70 `#` and then `RESP<N> - `; without them the name is `lss-<original name>`. Nothing is
  overwritten: a different file with that name is kept and the copy gets a suffix (`-2`, `-3`, ...).
  Merely mentioning `>lss` makes a copy too. **Screenshots can hold private information.** CCST makes git
  ignore `cc-sessions/` ([step 6](#6-check-what-git-ignores)); if you turned that off, `git add -A` stages the copies in a
  repository that does not ignore the folder itself.
- `marker-allow` - lets skills drop small marker files without a permission prompt.

## Per-project data store: `pdata`

Projects accumulate CSVs, JSON files and markdown logs that drift out of sync and cannot be
queried. `pdata` gives each project one SQLite database instead, while deliberately leaving
prose and free-form notes as ordinary files. It lives under your
`CLAUDE_SESSION_TOOLS_PROJ_ROOT` (`CCST_PROJECTS_ROOT` wins when it is set, and `~/cc` is used when neither is).
A project found only in `~/cc` is used there. If `ccst doctor` reports `pdata:projects-root:<project>`, that project has
`pdata` files in `~/cc` as well, which are not used: compare the two folders and merge what is missing by hand.

```sh
ccst pdata readiness-scan --project project:myproject   # read-only: what would block a migration?
ccst pdata init --project project:myproject             # dry run: classifies each file
ccst pdata init --project project:myproject --write     # migrate (backs up first, verifies after)

ccst pdata add --project project:myproject --group invoices --content '{"status": "open", "amount": 120}'
ccst pdata query --project project:myproject --group invoices --where 'status = "open"'
ccst pdata search --project project:myproject --group invoices --group letters --text acme \
  --date-field created_at --since 2026-01-01 --select content --snippet 40
ccst pdata schema list --project project:myproject
```

- **Search** - `ccst pdata search` finds records across one or more groups by substring or
  regex (case-insensitive by default), `--where` clauses and ISO date ranges, with `--select`,
  `--snippet`, `--sort`, `--limit` and `--count-only`; output is JSON or CSV. Use it rather
  than dumping a whole group to filter it elsewhere.
- **Limits** - `list`, `query` and `search` return everything unless you pass `--limit N`.
  `list` and `query` order oldest first, so a limit drops the newest records; any of the three
  that leaves matches out says so on stderr (for example `2 of 3 matching records shown`).
  `ccst pdata list --newest N` (and `query --newest N`) gives the latest N, printed oldest
  first. "Latest" means creation time: records imported from one file share that file's time,
  and the order within one second is arbitrary. `ccst doctor` WARNs
  (`pdata-fixed-limit:<file>`) about a `--limit` from 2 to 9999 written into your global
  `CLAUDE.md`, installed skills, or a project's `CLAUDE.md` or skills (for `search`, only
  without `--sort`); it does not read scripts or scheduled prompts. Delete the limit, or mute a
  deliberate one with `ccst doctor --mute <check>` (`--project project:NAME` for one project's files).
- **Output shapes** - read commands take `--format`, and each command's `--help` ends with an
  `Output:` section. A record's keys are `id`, `record_group`, `content`, `file_path`,
  `created_at`, `updated_at`, `version`, `deleted_at` and then the group's extension fields.

  | Command | `--format` (default first) | `json` shape |
  | --- | --- | --- |
  | `get` | table, json, csv | a one-element array of records |
  | `list`, `query` | table, json, csv | array of records |
  | `search` | json, csv | array of records (`--count-only`: a number) |
  | `schema list` | table, json, csv | `record_group`, `row_count`, `max_updated_at`, `has_extension_table` |
  | `schema show` | table, json, csv | `source`, `name`, `type`, `description`, `added_at` |

  CSV always starts with a header row, also when nothing matches. `add` prints the new id.
  An `add` or `update` naming a `--field` that is not registered fails and lists the ones that are.
- **Typed fields on demand** - records carry a flexible content field, and
  `ccst pdata schema add-field` adds typed columns when a record shape settles.
- **Safe edits** - soft deletes (`ccst pdata delete`), optimistic-concurrency versioning (a stale `update` or
  `delete` exits non-zero rather than clobbering), and `ccst pdata verify` as an integrity
  backstop (also run daily by a bundled job). `ccst pdata restore --project project:NAME --id UUID` brings a deleted record back.
- **Large folders** - `ccst pdata reorganize --project project:NAME --folder PATH --strategy by-year` (or `by-year-month`) sorts a
  folder's files into dated subfolders and updates the records that point at them. Dry run unless `--write`.
- **Multi-machine sync** - each project's database is published as a deterministic SQL dump
  inside the project folder, so any folder-sync service carries it between your machines. A
  vector clock per project means a genuine fork (two machines both edited) is flagged for
  your choice with `ccst pdata resolve`, never silently merged. Each machine has a confirmed
  identity (`ccst machine-identity show|confirm`).
- **UUID record ids** - record ids are UUIDs, so two machines can never hand out the same id
  for different records. Upgrading from 3.x needs a one-time `ccst pdata migrate-uuid` on every
  machine, from a plain terminal: follow
  [docs/pdata-uuid-migration-runbook.md](docs/pdata-uuid-migration-runbook.md). `ccst pdata migration-notice` prints a banner while a
  project still needs it, and nothing otherwise, for use in an install script.
- **New projects start well** - the first `pdata init` for a new project seeds starter
  folders and a `CLAUDE.md` with date-format and line-ending conventions. An existing
  `CLAUDE.md` is never touched.
- **Date hygiene** - writing a non-ISO date into a date-like field prints a warning, and
  `readiness-scan` flags dotted, compact, slash and long-form date columns before you
  migrate.
- **Session-output index** - `ccst pdata reconcile-session-output` indexes every session's
  `out/` deliverables across projects (a bundled job runs it weekly).

The `pm-pdata-*` skills walk Claude through the whole lifecycle: auditing a project,
migrating it, designing schemas for new record shapes, resolving conflicts, and rewriting
skills and docs that pointed at the old flat files.

## Usage and cost analytics: `claude-code-usage`

```sh
claude-code-usage query --group-by model,day --format markdown
claude-code-usage report --since 2026-10-01 --output report.md
claude-code-usage children <session-uuid-or-name>   # hook and subagent sessions under a parent
claude-code-usage reconcile               # cross-check totals against the independent ccusage tool
```

Groups by project, session, model, MCP server, plugin, tool or time period, in tokens and
dollars (using Anthropic's published prices). It separates subagent cost, already counted in
the parent session, from hook-review cost, billed separately, so totals are never
double-counted. Ask Claude _"analyse my Claude Code usage this month"_ and the
`analyse-cc-usage` skill runs these for you. `cccs-stats` reports the efficiency of the
command-review cache.

## Project records: `ccst pm`

Keeps track of the lines of work in a project (workstreams), their deadlines and next actions, and
work handed to other sessions, in the project's `pdata` store. A project opts in; until it does,
nothing is checked.

```sh
ccst pm adopt --project project:project-alpha --write    # opt in (leave --write off for a dry run)
ccst pm due --project project:project-alpha              # overdue, due soon, not checked lately
ccst pm show WS-01 --project project:project-alpha       # everything on one workstream
ccst pm overview --all-projects                  # where every project stands
ccst pm status --all-projects                    # records that break the standard
```

| Once a project has opted in | |
|---|---|
| Bad writes | `ccst pdata add` and `update` refuse missing fields, unlisted values and unknown workstreams |
| Tasks | `TaskCreate` is refused, with the command that records an action instead |
| Tags | `ccst pm link` ties a record or file to a workstream |

At the start of a session inside a project, due items are listed if there are any.

Setup, daily use, checks and errors: [the project records guide](docs/project-management.md).

## Configuration self-improvement loop: `ccst self-improvement`

Keeps your Claude Code configuration improving without anyone having to remember to review
it. The automated parts only count and propose; every change still goes through an
interactive review you approve item by item: the bundled
`review-session-and-improve-claude-setup` skill. Run `/review-session-and-improve-claude-setup`
to review the current session, or `/review-session-and-improve-claude-setup periodic` for the
periodic review the nudge asks for; Claude also uses it on its own to note friction (a denied
permission, a correction, a retry loop) as one Inbox line.

```sh
ccst self-improvement init              # turn the loop on: create the backlog (never overwrites)
ccst self-improvement collect-signals   # counts-only snapshot, health PASS/FAIL, one summary line
ccst self-improvement auto-review       # one headless, proposal-only review (at most once a week)
ccst self-improvement nudge             # would a review be nudged now? (records nothing)
ccst self-improvement status            # set up or not, snapshot, last reviews, headless cost
ccst self-improvement record-review --mode C --findings 3 --applied 1 --deferred 2
                                        # record an interactive review (the skill runs this)
```

**The loop is off until you run `ccst self-improvement init`.** It creates
`~/.claude/self-improvement-backlog.md` with empty `## Inbox` and `## Entries` sections. Until
a backlog with a `## Inbox` line exists, the nudge is silent, `auto-review` logs `skipped`
with cost 0 without calling the model or notifying anyone, and `collect-signals` still writes
its counts but sends no Telegram message and ends its line with `loop not set up (run ccst
self-improvement init)`. Nothing but `init` creates the backlog.

**Two weekly jobs are bundled and enabled by default** (registered by
`ccst ccsched-jobs install`, part of every install sync):

| Job | Runs | Schedule |
| --- | ---- | -------- |
| `self-improvement-signals` | `ccst self-improvement collect-signals` | every 7 days, catch-up 14 days, timeout 60 s |
| `self-improvement-auto-review` | `ccst self-improvement auto-review` | every 7 days, catch-up 14 days, timeout 300 s |

Once the loop is set up, `self-improvement-auto-review` uses your Claude Code subscription
usage: at most one paying run per 7 days, capped at USD 0.50, and none when there are no
signals and no new transcripts. To stop it, `ccsched disable self-improvement-auto-review`.
Until the loop is set up, each job still shows one line a week in the session-start digest
(`loop not set up`), with no model call and no Telegram message.

If another tool already registered jobs with these ids that run its own
`collect-signals.sh` / `run-headless-review.sh` scripts, CCST leaves them in place and
reports them in `ccst ccsched-jobs install` and `ccst doctor`. To switch to the bundled jobs:

```sh
ccsched remove self-improvement-signals
ccsched remove self-improvement-auto-review
ccst ccsched-jobs install --apply
```

- **`collect-signals`** counts backlog Inbox lines and their age, open backlog entries,
  `ccmsg` messages unclaimed for more than 14 days, hook denies in the last 7 days, the drift
  push count and "Open - none fixed" reliability rows in `~/.claude/skills/*/references/*.md`.
  It makes no model call. Loop health is PASS when an interactive review happened in the last
  21 days and the oldest Inbox line is at most 30 days old; auto-review health is PASS when the
  headless review ran or skipped in the last 8 days. On a FAIL it sends at most one Telegram
  message per 7 days (`--no-escalate` turns this off).
- **`auto-review`** builds a digest of at most 120 KB (the snapshot, the backlog, hook denies,
  any `~/.claude/usage-data/facets/`, and user text and tool errors from up to 15 recently
  changed transcripts) in a private temporary directory that is always deleted, then runs one
  `claude -p --model sonnet --max-budget-usd 0.50 --tools ""` call over it and appends the
  validated `- [date] [auto-review] <lever>: <friction> -> <proposal>` lines to the backlog
  Inbox. It never edits configuration.
  - **It uses your Claude Code subscription login only.** API keys and tokens
    (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, gateway and third-party provider
    credentials), the Bedrock/Vertex/Foundry and other provider or gateway switches, and the
    routing variables (`ANTHROPIC_BASE_URL`, `ANTHROPIC_UNIX_SOCKET`, `ANTHROPIC_CUSTOM_HEADERS`,
    provider base URLs)
    are removed from its environment, so the digest only goes to the first-party API; HTTP(S)
    proxies are kept. The run is logged as failed (cost 0) when `claude auth status` shows no
    subscription login. Its cost counts against your subscription usage: at most one paying
    run per 7 days, capped at USD 0.50 each, and none at all when there are no signals and no
    new transcripts. Every attempt is logged with its cost; a failed or over-budget run sends
    one Telegram message.
- **The `self-improvement-nudge` hook** stays silent until the loop is set up. Then it shows one line at session start, at most once a
  day, when a review is due: the last interactive review is 30 or more days old (or none is
  recorded), the signal total is 10 or more, or the last review is 14 or more days old and a
  signal is non-zero.

**State** lives in `~/.local/share/claude/self-improvement/` as flat files with a fixed format
that other tools may also read and write:

| File | Written by | Content |
| ---- | ---------- | ------- |
| `signals.env` | `collect-signals` | `KEY=value` counts, health results and the collection time |
| `reviews.log` | `auto-review` and `record-review` | one line per review: `<ISO time> mode=<B\|C> findings=<n> applied=<n> deferred=<n>` or `<ISO time> mode=auto status=<ran\|skipped\|failed\|over-budget> sessions=<n> proposals=<n> cost_usd=<x\|unknown> duration_s=<n>` |
| `drift-push-count` | any tool that tracks unpushed config changes | one integer; `unavailable` in the snapshot when absent |
| `last-nudge`, `last-escalation` | the hook, `collect-signals` | one `yyyy-MM-dd` date |
| `last-auto-review` | `auto-review` | modification time = start of the last completed run |

The backlog is `~/.claude/self-improvement-backlog.md` (a symlink is followed). It needs a
`## Inbox` section for proposals and a `## Entries` section with `- status: <status>` lines;
without it the Inbox counts are `unavailable` and the loop counts as not set up. The
review skill consolidates Inbox lines into entries, shows a checkpoint table, applies only the
rows you approve and ends every review with `ccst self-improvement record-review`, which writes
the `mode=B`/`mode=C` line loop health reads. The nudge and the FAIL message name
`/review-session-and-improve-claude-setup periodic`. Removing the backlog's `## Inbox` line
turns the loop off again.

**Upgrading with an older copy of the skill.** If
`~/.claude/skills/review-session-and-improve-claude-setup` is a real directory rather than a
symlink (for example a copy another tool installed before CCST bundled the skill), the skills
step of the install sync refuses to replace it: `ccst skills install --apply` and
`ccst install-everything --apply` exit 1, and `ccst doctor` reports
`skill:review-session-and-improve-claude-setup` (and, after a failed automatic sync,
`install:synced`) as FAIL. Delete that directory (or move it outside `~/.claude/skills/`), stop
whatever tool copied it from copying it again, then run `ccst install-everything --apply`.
`ccst skills install --apply --force` instead moves it to a `.bak-<timestamp>` directory next to
it, which still holds a `SKILL.md` that Claude Code would load as a second copy, so delete that
backup afterwards.

`ccst doctor` WARNs (`self-improvement:loop`) while either job is enabled and the loop is not
set up. If you do not want the loop, `ccst doctor --mute self-improvement:loop` keeps that
WARN out of `ccst doctor` and the weekly drift report.

## Bundled skills

30 skills are installed into `~/.claude/skills/` by `ccst skills install --apply` (part of
`install-everything`). Claude loads each one when its description matches what you ask for.
Each lives in `src/cc_session_tools/skills/<name>/SKILL.md`.

- **Finding and managing sessions**: `find-claude-code-session`, `list-empty-sessions`,
  `delete-sessions`, `move-session`, `clean-hook-sessions`
- **Cross-session coordination**: `send-session-message` (for `ccmsg`),
  `manage-recurring-cc-jobs-using-ccsched`
- **Context and cost**: `compact-smart` (drafts the `/compact` instruction that preserves
  what matters), `context-override`, `reduce-persistent-context` (measures and trims the
  fixed per-session context footprint), `analyse-cc-usage`
- **Per-project data (`pdata`)**: `pm-pdata-do-init`,
  `pm-pdata-do-audit-and-prepare-to-migrate`, `pm-pdata-design-schema`,
  `pm-pdata-resolve-conflicts`, `pm-pdata-do-update-consuming-skills`,
  `pm-pdata-do-update-project-docs`, `pm-project-layout-reference` (folder conventions and the
  workstream and deadline record standard),
  `pm-project-mirror-reference` (the shared reference for the project mirror skills you create with
  `pm-create-project-mirror-skill`; includes a report renderer), `pm-create-project-mirror-skill`
  (creates a mirror skill for a new source of records), `pm-do-project-weekly-orchestration`
  (a periodic project orchestration session: catch-up since the previous one, decisions, actions, a
  handover note), `pm-update-central-files` (end-of-session wrap-up: mirrors correspondence, cross-references, updates records and files), and the deprecated fallback
  `pm-pdata-do-manual-migration`
- **Multi-agent patterns**: `select-agent-model` (Haiku, Sonnet, Opus or Fable for a subagent),
  `do-executor-critic-assessor-loop` (an iterate-and-critique quality loop)
- **Document extraction**: `extract-to-text` (docx, doc, rtf, odt, pptx, eml, msg, pdf
  including scanned pages via OCR, xlsx, xls) and `extract-pptx`
- **Safety**: `generate-8digit-code`, `update-command-cache`
- **Configuration review**: `review-session-and-improve-claude-setup` (the interactive half of
  the [self-improvement loop](#configuration-self-improvement-loop-ccst-self-improvement))

`ccst skills install` and `ccst skills uninstall` manage them individually if you want a
subset.

## Teaching Claude the conventions: `claude-md`

The conventions above are not magic; they are taught. `ccst claude-md install` inserts
small, sentinel-delimited sections into your global `~/.claude/CLAUDE.md`, each
independently installable:

```sh
ccst claude-md install --apply                      # every section but the optional one
ccst claude-md install --section reply-format --apply   # the optional one
ccst claude-md install --section workflow --apply   # just one
ccst claude-md uninstall --section agents --apply   # remove one
ccst claude-md backups list                         # saved copies of hand-edited sections
```

| Section        | Teaches Claude                                                   |
| -------------- | ---------------------------------------------------------------- |
| `messaging`    | to use `ccmsg` proactively to leave notes for other sessions     |
| `workflow`     | the `working/` to `out/` convention and a mandatory `WORKLOG.md` |
| `agents`       | when to use subagents, their folders, and at most 3 long ones    |
| `confirm-gate` | when to use an 8-digit code, and when to check and then act      |
| `date-format`  | `yyyy.MM.dd` in filenames, `yyyy-MM-dd` everywhere else          |
| `reply-format` | optional: a numbered header and numbered points in every reply   |

`reply-format` changes how every reply looks, so no install or upgrade adds it by itself. An upgrade asks once in a
terminal whether you want it; elsewhere it prints one line. Until you choose, `ccst doctor` WARNs `claude-md:reply-format`.

| To | Run | Check |
|---|---|---|
| Add it | `ccst claude-md install --section reply-format --apply` | `ccst doctor --all` shows `claude-md:reply-format` as OK |
| Decline it, and stop the question and the WARN | answer `n`, or `ccst doctor --mute claude-md:reply-format` | `ccst doctor --list-mutes` lists it |
| Be asked again | `ccst doctor --unmute claude-md:reply-format` | `ccst doctor` WARNs again |
| Remove it | `ccst claude-md uninstall --section reply-format --apply` | the WARN returns; mute it to decline |

Each is a plain block you can read, edit or override. If you hand-edit a managed block, the
next install saves your version first (`ccst claude-md backups show <id>`), and
`ccst doctor` warns you before that happens.

## Command reference

`ccst <noun> <verb>` is the administrative umbrella. Run `ccst <noun> --help` for every
flag.

| Noun                 | What it is for                                                            |
| -------------------- | ------------------------------------------------------------------------- |
| `install-everything` | run every install step, then a health check (dry run unless `--apply`)    |
| `doctor`             | health check; `--all`, `--drift`, `--mute CHECK`, `--unmute CHECK` (both take `--repo` or `--project`), `--list-mutes` |
| `hooks`              | install/uninstall hooks, manage the review allowlist, `run <name>` a hook |
| `skills`             | install/uninstall the bundled skills                                      |
| `claude-md`          | install/uninstall the managed `CLAUDE.md` sections, list/show backups     |
| `shell`              | install/uninstall the `ccl` shell function                                |
| `ccsched-jobs`       | install the bundled scheduled jobs                                        |
| `pdata`              | the per-project data store (see above)                                    |
| `projects`           | `list`: every project and repo, by the names that commands take (`--json` for programs) |
| `upgrade`            | finish an upgrade: records, messages, names in your files and jobs, task lists, health check. Asks before each change (`--dry-run`) |
| `names`              | `check`: what still has names without their kind; `rewrite`: qualify the names in your instruction files; `migrate`, `rollback`: the records of 6.x |
| `pm`                 | project records: `adopt`, `status`, `due`, `show`, `link`, `overview`     |
| `models`             | `status` and `check`: is the `select-agent-model` advice current?         |
| `machine-identity`   | show/confirm this machine's name, used by `pdata` sync and `sessions list` |
| `sessions`           | inspect `sessions.db`; one-shot schema migrations                         |
| `repair`             | repair known `sessions.db` corruption                                     |
| `gate`               | `log` used approvals; `verify` that listed actions still need a code; `install-hooks`, `uninstall-hooks` for the git hooks, which run `pre-commit` and `pre-push` |
| `git-ignore`         | `install`/`uninstall` the block in your global git ignore file ([step 6](#6-check-what-git-ignores)) |
| `gc`                 | `report` and `prune` orphaned per-session data                            |
| `telemetry`          | `query` and `trim` the hook log; `recover` a command from its hash        |
| `migrate`            | one-shot migrations from legacy flat-file stores to SQLite                |
| `context-override`   | toggle the context-window warning for the current session                 |
| `orch`               | start a project's weekly orchestration session (same as `ccp`); `init`, `status`, `run`, `stop` |
| `self-improvement`   | init, signal snapshot, headless review, nudge preview, status (see above) |

### Names of projects and repos

`project:<name>` is a folder directly under `CLAUDE_SESSION_TOOLS_PROJ_ROOT`, `repo:<name>` one directly under
`CLAUDE_SESSION_TOOLS_REPO_ROOT`. Every command with a project argument takes both, so a project and a repo may have the same
name. `ccst projects list` shows them all.

- A name without its kind is refused: nothing is read or changed, the exit code is 2, and the whole command to use instead is printed. When a project
  and a repo have the name, you get both commands. [`ccst names`](#write-names-with-their-kind-ccst-names) corrects your instruction files.
- The path of a project or repo, or of a folder inside it, works in place of the name when it starts with `/` or `~`.
- JSON output has the qualified name as `project` and `ref`, and the plain one as `name`.
- Only projects have records (`ccst pdata`, `ccst pm`) and weekly orchestration (`ccp`) at present; repos follow in a later release.

| Message | Cause and fix |
| --- | --- |
| `... does not say which kind it is` | The name has no kind. Use the command, or one of the two, that the message prints |
| `... names no project and no repo` | No folder can have that name. Write `project:<name>`, `repo:<name>` or a path that starts with `/` or `~` |
| `... is a repo, and repos get records in a later release` | Record commands take projects only. Nothing was made |
| `cannot read ...` (`ccst projects list`, exit 1) | The list lacks the folders of that root. Give your terminal access to it |
| `cannot tell whether ...: ... cannot be read`, `cannot find ...` | A root cannot be read, so the name may be a repo's or a project's. Give access to the root, mount its drive or correct the variable; or write the kind, as the message says |
| `cannot start project:...`, `cannot find a project named ...`, `... is set to ..., which cannot be read`, WARN `pdata:projects-root` | The projects root cannot be read. Give your terminal access to it |
| `not published: ... cannot be read` | The same for a store without a folder. It is published once the root can be read and no repo has the name |
| `... is a link to ..., so no session gets messages for it` | Send to the folder that the message names |
| `there is no project:...` | Spell the name as the folder is, also in upper and lower case: `ccst projects list` |
| `there is no project:..., only repo:...` | To start a new project of that name: `ccst pdata init --project project:<name>` |
| `No project and no repo has that name` | Spell the name as the folder is, and write its kind: `ccst projects list` |
| `not published: project:... has records but no folder` | An older version made a store for the name of a repo. If it is a project, run the command in the message; otherwise leave it |
| `pdata:store-names` FAIL in `ccst doctor` | A store or folder has `:` in its name. Move its contents to the real project, or rename it |

### Write names with their kind: `ccst names`

Commands refuse a name without `project:` or `repo:`, also when your own instruction files give it to a session. Two commands help:

- `ccst names check` lists what is in the way of names with their kind. It changes nothing. It looks at the record stores, the free space, messages, mutes,
  scheduled jobs, task lists and instruction files.
- `ccst names rewrite` puts `project:` or `repo:` before the names in the CCST commands of your instruction files: the `CLAUDE.md` files of your roots,
  projects and repos (three folders deep), their `prompts/*.md` and skills, and your own skills. Give files to look at those only.

Neither reads `.claude/commands`, `.claude/agents`, `.claude/rules`, hook commands in `settings.json`, scripts (also those of skills and scheduled jobs) or
the files that the `CLAUDE.md` of a project or repo imports. Look at such a file by name: `ccst names rewrite <file>`. Files that are neither Markdown nor
a shell script are only listed, never changed. Check: each line it prints for the file has a line number and what to write. Nor does either read open
requests to mirror a project (`mirror_requests`): they are forgotten after an hour.

**If a file is shared with another machine (a synced folder, a repository), rewrite it only when every machine has CCST 6.24.0 or later**
(`ccst --version` on each). An older version takes `project:<name>` for the name of a new project. CCST cannot check this for you.

1. Look: `ccst names check`. Check: the last line says whether something is in the way, and the exit code is 1 if so, else 0.
2. Look at the changes: `ccst names rewrite`. Check: each change is the word `project:` or `repo:` and nothing else, and the last lines say how many files
   would change.
3. Write: `ccst names rewrite --write`. Check: it prints `changed:` for each file and the command that takes it back, and `ccst names rewrite` then says
   `No file to change.` It never commits: see `git diff` in your repositories.
   It refuses while your records wait for `ccst upgrade`, or while a `ccst` older than 6.24.0 is on your PATH.
4. Change by hand what it lists under `Not changed` and `To change by hand`. It never edits your global `~/.claude/CLAUDE.md`, the files that one imports, or
   copies of them: `ccst upgrade` in a terminal asks about each of these, and about jobs. Check: `ccst names check` lists no instruction file any more.
5. To go back: `ccst names rewrite --undo <time>`, with the time that step 3 printed. Check: it prints `put back:` for each file.

It changes a name only in a command in a code block or between backticks, and only when exactly one of your roots has a folder of that name (where a command takes only projects, a repo of that name does not count). It never changes
prose, or a file in a folder of evidence, correspondence, meeting notes, sessions, dumps or archives. The copies are in
`~/.local/share/claude/migration-backups/`.

| Message | Cause and fix |
| --- | --- |
| `both project:... and repo:... exist` | Only you know which one is meant. Write it |
| `no project and no repo has this name` | Often an example, which can stay. Otherwise correct the name |
| `only repo:... has this name, and the command takes projects` | The command reads records or starts `ccp`, and repos have neither yet. Correct the name, or leave it |
| `a placeholder or variable` | Write `project:<name>` in place of `<name>`, or put the kind in the variable |
| `in plain text, ...`, `in a comment`, `inside a quoted text`, `in a here-document`, `in a list of words`, `in a code block of another language`, `in a file that is neither ...`, `not at the start of a command`, `after --` | It may be no command. If it is one, write the name that the message gives |
| `in or after a quoted text, bracket or here-document whose end is not clear` | From there on nothing in that block is changed. Write the names there yourself |
| `is too long or too deeply nested to check from line ... on` | A block has over 50,000 characters or 20 levels of `"$(...)"`, or the file over 200,000 characters. Nothing from that line on is read or changed: look there yourself, or split the block or file |
| `the job ... has a text that is too long or too deeply nested to check` | The same for a scheduled job. Look at its command: `ccsched show <job>` |
| `... cannot be read, so it is not certain what the name means` | Give access to that root or mount its drive, then run it again |
| `is in .../, which is kept as it is` | Evidence, letters, sessions, dumps and archives stay as they were written |
| `was changed meanwhile` | You or a session saved the file while the command ran. Run it again |
| `was edited since` (`--undo`) | The file has newer changes, so it stays. The message names the copy of the old text |
| `is read-only`, `cannot be read`, `cannot be looked into` | Correct the permissions of the file or folder, then run it again |
| `there is no run of ...` (exit 2) | Use one of the times that the message gives |
| `the list ... is damaged` (`--undo`, exit 2) | Nothing was put back. Copy the old texts back from the folder that the message names |
| `the job ... gives the bare name ...` | `ccst upgrade` in a terminal changes it after a yes when the name is certain. Otherwise edit the job as the message says. A job fails in 7.0.0 with nobody watching |
| `the job ... fills in a name ...` | Look where the variable gets its value, and put `project:` or `repo:` there |
| `has a name that no command can use` | The file is no store that CCST made, for example a `._` file of macOS. Move it out of the folder |
| `could not be checked: its last changes are still in the -wal file` | Run any `ccst pdata` command on that project once, then check again |
| `... differ only in case: the store ... has no folder of its own spelling` | Rename the folder as the message says |
| `has to move to ..., which exists` | A file is where 7.0.0 puts the store. Look at it and move it away |
| `nothing was changed: the records and messages are not in the form of 7.0.0 yet` | `ccst upgrade` first |
| `nothing was changed: ... is ccst ..., which takes project:<name> for ...` | An older `ccst` is on your PATH. Upgrade or remove it |
| `names:stale-texts` WARN in `ccst doctor` | An instruction file has bare names: step 2 |
| `names:no-folder` WARN in `ccst doctor` | A project has records and no folder. They stay usable. If that is right: `ccst doctor --mute names:no-folder --project project:<name>` |
| `names:case` WARN in `ccst doctor` | Two names differ only in case. Rename one if you confuse them |
| `could not be checked: ...` from any of the three | A root cannot be read. Mount its drive or give access to it |

Other commands: `ccd`, `ccr`, `ccs`/`ccl`, `ccdapi`, `ccrapi`, `ccp`, `ccmsg`, `ccsched`,
`claude-code-usage`, `cccs-stats`. Every command has `--help` and `--version`.

## Configuration

Nothing here is required beyond the two root variables in [Install](#install).

| Setting                                  | Purpose                                                                      |
| ---------------------------------------- | ---------------------------------------------------------------------------- |
| `CLAUDE_SESSION_TOOLS_REPO_ROOT`         | loose session root (code repositories)                                       |
| `CLAUDE_SESSION_TOOLS_PROJ_ROOT`         | strict `<project>-<label>` session root; also where `pdata` projects live (default `~/cc`) |
| `CCST_GIT_HOOKS`                         | `0` stops `ccst install-everything` and upgrades from adding the [git hooks](#codes-for-shell-commands), and the line in an existing global one, that keep sessions off protected branches (on by default); `1` also adds the push hook where the gate does not cover `publish` |
| `CCST_GIT_IGNORE`                        | `0` stops `ccst install-everything` and upgrades from keeping a [block in your global git ignore file](#6-check-what-git-ignores) (on by default) |
| `CCST_PROJECTS_ROOT`                     | where `pdata` and `pm` projects live, when that is not the session root      |
| `CCST_CONFIRM_8DIGIT_GATED_TOOLS`        | comma-separated tool names that require the 8-digit code (none by default)   |
| `CCST_CONFIRM_8DIGIT_EXCEPTIONS`         | JSON array of rules exempting gated calls from the code (none by default)    |
| `CCST_ENFORCE_8DIGIT`                    | `warn` lets unconfirmed gated calls through; anything else blocks (default)  |
| `CCST_REVIEW_BLOCK`                      | `1`: a command the security review calls dangerous needs the code (default: it says so and runs) |
| `CCST_REVIEW_UNAVAILABLE`                | a command that review could not check: `ask` you (default), `allow` or `block` |
| `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS`      | kinds of shell action that need the code (none by default)                   |
| `CCST_GATE_PROTECTED_BRANCHES`           | branches a push to which is a publish (default `main,master`)                |
| `CCST_GATE_BRANCH_PUSHES`                | `free`: ordinary updates of a protected branch need no code (default `code`) |
| `CCST_GATE_BROKER_URL`, `CCST_GATE_BROKER_KEY` | the service that lets you [approve codes from your phone](docs/approve-from-your-phone.md) (off unless both are set) |
| `CCST_GATE_BROKER_TOKEN_FILE`            | the file with that service's token (default `~/.config/ccst/ccst-gate-broker-token-file`) |
| `CCST_GATE_TYPED_CODES`                  | `off`: only that service approves; a code typed in the conversation does not (default: typed codes approve) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram push for scheduled-job outcomes (also read from `~/.creds`)         |
| `CCST_SCREENSHOT_DIR`                    | directory (or `:`-separated list) searched by `>lss` ([`last-screenshot`](#other-hooks)) |
| `CCST_API_KEYS_FILE`                     | alternative path for the `ccdapi`/`ccrapi` key file                          |
| `CCST_MACHINE_NAME`                      | explicit machine identity for `pdata` multi-machine sync                     |
| `CCS_DEFAULT_GLOBAL=1`                   | make `ccs`/`ccl` search globally by default                                  |
| `CCST_NO_AUTO_SYNC=1`                    | disable the automatic post-upgrade install sync (CI, bisecting, development) |
| `CCST_NO_UPDATE_CHECK=1`                 | turn off the up-to-date notice and its daily lookup (also off when `CI` is set), and `ccst models check` |

### Up-to-date notice

On by default. When a newer `claude-code-session-tools` is on PyPI, an ordinary `ccst` command
prints one line on stderr (stdout is never touched) naming the two versions and
`uv tool upgrade claude-code-session-tools`, at most once a day per release.

- The line comes from a cache in `sessions.db`; a command never waits for the network. At most once
  a day a command in a terminal starts a detached background lookup, so the notice appears from the
  next command on.
- What is sent: one HTTPS request for `https://pypi.org/pypi/claude-code-session-tools/json` with
  the User-Agent `claude-code-session-tools-update-check` and httpx's standard Accept,
  Accept-Encoding and Connection headers. No version, path, user or session data. PyPI sees your IP
  address and that a ccst install asked, about once a day. `HTTPS_PROXY` is honoured.
- Silent when stderr is not a terminal (hooks, scheduled jobs, pipes, redirected logs), for
  `ccst hooks run`, `doctor`, `install-everything`, `sessions`, `repair`, `migrate`,
  `install`/`uninstall` verbs and `ccst update-check`, for path/editable/VCS installs, when `CI` is
  set, and on any failure (offline, timeout, unreadable store).
- Turn it off: `export CCST_NO_UPDATE_CHECK=1` in your shell profile. There is no config-file
  setting; ccst has no user config file.
- `ccst update-check status` shows whether it is on, the latest known version and the lookup
  timings; `--refresh` looks up now.

### Model advice check: `ccst models`

The `select-agent-model` skill says which Claude model suits which kind of subagent. That advice ages
when a new model ships, so the skill records the models it was written for.

- `ccst models status` shows those models, the review date and whether the check is on. No network.
- `ccst models check` compares them with the published list and prints what changed: a newer model, a
  new family, or a model no longer listed.
- The bundled job `agent-model-review-weekly` runs the check every 7 days; the result is in the
  session-start digest. To see it registered: `ccsched list`.
- What is sent: one HTTPS request for `https://platform.claude.com/docs/en/models/overview.md` with the
  same User-Agent as the up-to-date notice and httpx's standard headers. No user, path or session data.
- Turn it off: `ccsched disable agent-model-review-weekly` stops only the weekly run.
  `CCST_NO_UPDATE_CHECK=1` turns off the check and the up-to-date notice.

| `ccst models check` says | Exit | Fix |
| ------------------------ | ---- | --- |
| `is up to date` | 0 | nothing to do |
| `off (CCST_NO_UPDATE_CHECK is set)` | 0 | unset the variable to turn the check on |
| `needs a review` | 3 | `uv tool upgrade claude-code-session-tools`; if that changes nothing, no release has the new advice yet |
| `could not check ...: the request failed`, or `answered with status` | 4 | check the connection and run `ccst models check` again later |
| `could not check ...`, naming the `Claude API ID` row | 4 | the page has changed; upgrade ccst, or report it if already on the latest version |

## Health checks, upgrades and uninstalling

- **`ccst doctor`** checks PATH, environment, `settings.json`, hooks, skills, data stores,
  version drift against PyPI, and whether the install is in sync. By default it prints only
  problems. A bundled job runs `ccst doctor --drift` weekly so problems reach you without you asking.
- **Muting a problem you accept**: `ccst doctor` and the weekly job then leave it out. `ccst doctor`
  says how many it left out, `--all` shows them as `[MUTED]`, and they do not count in the exit code.

  | Command | Mutes |
  | --- | --- |
  | `ccst doctor --mute git:commit-hooks` | the check, for every repository or project |
  | `ccst doctor --mute git:commit-hooks --repo repo:project-alpha` | that repository only; give `repo:<name>` or its path |
  | `ccst doctor --mute pm:records --project project:project-alpha` | that project only |
  | `ccst doctor --list-mutes` | nothing: lists the mutes, each as `--unmute` takes it |
  | `ccst doctor --unmute git:commit-hooks --repo repo:project-alpha` | nothing: removes that mute |

  `--repo` works with `git:commit-hooks`. `--project` works with `names:no-folder`, `pdata-fixed-limit`, `pdata-init:pending`,
  `pdata:projects-root`, `pdata-verify`, `pm:records`, `migration-to-4.0.0:pdata-uuid` and `migration-to-7.0.0:names`.
- **Upgrading**: `uv tool upgrade claude-code-session-tools` (or `pip install -U claude-code-session-tools`).
  The next `ccst` command notices the new version and re-runs the install itself. Run
  `ccst install-everything` (dry run) any time to preview what it would change.
- **From 6.x to 7.0.0**: after the installation run `ccst upgrade`. It moves your records and messages, shows the names to correct in your files and jobs and asks before it
  changes them, and says what is left. [Upgrade from 6.x to 7.0.0](docs/upgrade-to-7.0.0.md) has the steps, the way back and the errors.
- **Data migrations**: a major version that changes on-disk data ships a `ccst doctor` FAIL
  and a one-shot `ccst migrate ...` command, and a SessionStart hook surfaces it. See
  [CHANGELOG.md](CHANGELOG.md) before a major upgrade.
- **Uninstalling**: first `ccst gate uninstall-hooks --apply`, and take the lines out of any hook you added them to yourself. A repository that has
  moved out of your repository folder keeps its hooks; delete the files in its `.git/hooks` that say "Written by `ccst gate
  install-hooks`". Do the same before you go back to a version below 6.11.0, which would refuse every commit by a session. Then `ccst hooks uninstall --apply`, `ccst skills uninstall --apply`,
  `ccst claude-md uninstall --apply`, `ccst git-ignore uninstall --apply` and `ccst shell uninstall --apply` remove what CCST
  added (everything is dry run until you pass `--apply`), then
  `uv tool uninstall claude-code-session-tools`. Your session directories and data stores are left in
  place.

## How it fits together

CCST is deliberately not a server or a shared team tool. It is local infrastructure for one
person running Claude Code hard, on one or more of their own machines. Everything is SQLite
under `~/.local/share/claude/`, one file per subsystem (sessions, messages, scheduler,
telemetry, command cache), and all of it is inspectable with `ccst telemetry query`,
`ccst gc report`, `ccst sessions list`, or a plain `sqlite3` shell. Telemetry stores only a
hash of each reviewed or refused command (plus, for `bash-hard-deny` refusals, fixed rule and
trigger identifiers); `ccst telemetry recover <hash>` finds the command behind it in the firing
session's transcripts. `ccst doctor` is the one
command that checks all of it at once. Run it any time something feels off.

## Contributing

Development uses git worktrees and `uv`; see `.claude/CLAUDE.md` in this repo for the
workflow, versioning policy and release process. Changes follow an OpenSpec proposal process
under `openspec/`. Release history is in [CHANGELOG.md](CHANGELOG.md).

The repository is public, so personal details must never be committed. Install the guard hooks
once per clone with `python3 scripts/pii_hooks.py install`; setup checks, what each hook covers and
an error-to-fix table are in [docs/personal-details-guard.md](docs/personal-details-guard.md).

## License

MIT
