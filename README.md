# claude-code-session-tools

Claude Code on its own is great. But once you're running parallel sessions across a codebase, orchestrating subagents, or doing sustained work over days and projects, the overhead starts to compound: sessions with UUID names you can't recognise, working files scattered through your repo root, no idea where your token budget went, and nothing stopping a background agent from pushing to main while you're away.

CCST is an opinionated toolkit that addresses this directly. It keeps sessions named and findable, gives Claude a consistent place to write its working files, gates high-stakes actions behind a confirmation step, and tells you exactly what each model and project cost you.

Three concerns, one repo, for life on the [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI:

1. **Session management** — start, resume, find, relocate, and delete Claude Code sessions from the shell, with tagged dated session directories that don't pollute your repo root.
2. **Usage analytics** — parse `~/.claude/projects/**/*.jsonl` into tokens-and-dollars breakdowns by project, session, model, MCP server, plugin, and tool.
3. **Hook library** — Python package (`hooks`) providing Claude Code SessionStart / PreToolUse / PostToolUse / UserPromptSubmit / Stop hook implementations, invokable via `ccst hooks run <name>`.

The repo ships seven CLIs, one shell helper, ten bundled skills, ten bundled hooks, and eight
bundled scheduled jobs:

**CLIs and shell helper**

| | What it does |
|---|---|
| **`ccd <tag>`** | Start a new session with a pre-created `cc-sessions/<date>-<tag>/` directory and a tagged display name. |
| **`ccr <fragment>`** | Resume an existing session by typing any substring of its name. |
| **`ccs [query]`** | Search across your sessions by name, file contents, or transcript messages. No query → list all sessions newest-first. |
| **`claude-code-usage`** | Multi-dimensional usage analytics CLI: query/group/filter by project, session, model, MCP server, plugin, tool, day/week/month/year. Reconciles dollar totals against `ccusage`. |
| **`ccst <noun> <verb>`** | Umbrella CLI for hook and skill management: install, uninstall, health-check, shell helpers, telemetry trim, global CLAUDE.md messaging block. |
| **`ccmsg <command>`** | Inter-session messaging CLI: send, deliver, read, list, claim, and archive durable messages between Claude Code sessions. |
| **`ccsched <command>`** | Scheduled-task CLI: register, list, edit, rename, enable/disable, and remove recurring jobs; inspect status; one-shot sweep. |
| **`ccl` (shell fn)** | Shell function wrapping `ccs` for list-mode usage. Installed by `ccst shell install`. |

**Bundled skills** (installed via `ccst skills install`)

| | What it does |
|---|---|
| **`analyse-cc-usage`** | Wraps `claude-code-usage`. Lets a Claude Code session answer "how much have I spent on Opus this month?" without you typing the CLI yourself. |
| **`delete-sessions`** | Permanently deletes one or more sessions (cc-sessions dir + JSONL transcript + .tag file). Dry-run by default; requires an 8-digit confirmation code to execute. |
| **`find-claude-code-session`** | Wraps `ccs`. Lets a Claude Code session locate one of your prior sessions by name or content and offer a `ccr` command to resume it. |
| **`generate-8digit-code`** | Generates a cryptographically secure 8-digit confirmation code via `secrets.randbelow`. LLMs are statistically biased random number generators — this ensures gated-action codes are genuinely unpredictable. |
| **`list-empty-sessions`** | Wraps `ccs --emptiness only`. Finds sessions you never actually typed in — accumulate from accidental `ccd` invocations or abandoned starts. |
| **`move-session`** | Move, rename, or move+rename a session while keeping its `~/.claude/projects/<encoded-cwd>/<uuid>.jsonl` transcript resumable. |
| **`reduce-persistent-context`** | Measures the fixed per-session context footprint (CLAUDE.md, skill descriptions, MCP tool names, hooks, harness baseline), ranks reduction candidates by token-saved-per-risk, and applies approved reductions behind 8-digit confirmation. |
| **`send-session-message`** | Guides recipient choice, message composition, and confirmation when sending an inter-session message via `ccmsg send`. |
| **`manage-recurring-cc-jobs-using-ccsched`** | Translates natural-language cadence requests into `ccsched add` calls; disambiguates `ccsched` (local recurring jobs) vs `/schedule` (cloud cron) vs `/loop` (in-session poll). |
| **`clean-hook-sessions`** | Archives (tar.gz, verified) then deletes `bash-security-review`'s own hook-security-check session transcripts, which otherwise pile up by the thousands and pollute `claude --resume`/`--continue`. Dry-run by default; 8-digit gated for `--execute`. Also runs unattended weekly via the bundled `clean-hook-sessions-weekly` job. |

**Bundled hooks** (installed via `ccst hooks install`)

| | What it does |
|---|---|
| **`session-tag`** (SessionStart) | Writes a `<uuid>.tag` file so `claude-code-usage` can map session UUIDs to human-readable names. |
| **`last-screenshot`** (UserPromptSubmit) | Resolves your newest screenshot for the `>lss` token and injects its path. Requires `CCST_SCREENSHOT_DIR`. |
| **`bash-hard-deny`** (PreToolUse) | Categorical hard-deny gate for Bash: destructive file ops (`rm`/`rmdir`/`unlink`/`shred`, incl. inline python/node and script-file/heredoc forms), delete-by-move to a tmp-like location, `git branch`/`git push` branch deletion, `gh api`/`gh release` delete, destructive curl/wget methods, `sudo`, and direct telemetry-log reads. Runs before every other Bash hook; a match here can never be overridden in-session (the message tells you to run the command yourself in a separate terminal). |
| **`bash-security-review`** (PreToolUse) | Tiered Bash command security review: trivial/read-only pre-filters, heuristic escalation, a reviewed-script allowlist (script path + content hash, managed with `ccst hooks allowlist list\|add\|remove\|verify`), a command cache, and a slimmed `claude -p` LLM fallback (~770 tokens per review instead of ~50k+). |
| **`marker-allow`** (PreToolUse) | Auto-approves a bare `touch` of a skill marker under `~/.cache/claude/markers/` (and nothing else), so marker-gated skills can refresh their TTL marker without a permission prompt. |
| **`confirm-8digit`** (PreToolUse) | Blocks a configurable set of high-stakes tool calls unless the user repeats back an 8-digit confirmation code. |
| **`after-response`** (Stop) | Touches a `.last-active` sentinel so `ccs --order-by active` can sort sessions by recency of Claude activity. |
| **`worklog-guard`** (PreCompact, matcher: `manual`) | Blocks manual `/compact` if the session's WORKLOG.md is stale, so progress isn't lost to compaction unrecorded. |
| **`messaging-deliver`** (SessionStart + UserPromptSubmit) | Sweeps `ccmsg.db` (under `~/.local/share/claude/`, overridable via `CCST_MESSAGES_ROOT`) for messages addressed to this session and injects a compact digest as additional context. Handles auto-read, read-receipts, first-claim-wins claims, and 14-day archival without prompting. |
| **`catchup`** (SessionStart) | Reconciles the scheduled-job registry, launches owed jobs as detached workers, and surfaces previously-completed runs as a digest. |
| **`catchup`** (UserPromptSubmit) | Surfaces (reaps) completed scheduled runs on a throttle (60 s), so a job launched at session start surfaces at the next prompt in the same session. |

**Bundled scheduled jobs** (installed via `ccst ccsched-jobs install`)

| | What it does |
|---|---|
| **`pm-session-output-reconcile`** | Weekly backfill of the session-output index (`ccst pdata reconcile-session-output --all-projects`) for anything the `pm-update-central-files` skill's own per-session registration step missed. |
| **`pdata-verify-all`** | Daily integrity check (row-count parity, file_path resolution, suspicious double-updates) across every project's data store; a machine with no pdata-adopted projects yet counts as a pass, not a failure. |
| **`ccst-doctor-drift-weekly`** | Weekly `ccst doctor --drift` run, surfacing un-muted configuration drift (see [Automatic install sync](#automatic-install-sync)). |
| **`session-gc-report-weekly`** | Weekly `ccst gc report`, listing orphaned per-session-uuid entries across the scheduler, messaging, and session-env stores (never deletes anything itself — its output suggests `ccst gc prune` when it finds orphans). |
| **`update-command-cache-reminder`** | Fortnightly reminder to curate the `bash-security-review` command cache from `fires.jsonl`. |
| **`telemetry-trim-weekly`** | Weekly `ccst telemetry trim`, keeping `telemetry.db` bounded by size and age. |
| **`ccsched-no-op-demoing-job-visibility`** | Twice-daily no-op whose only purpose is confirming the scheduled-job notification pipeline (Telegram delivery + the SessionStart digest) is actually working. |
| **`clean-hook-sessions-weekly`** | Weekly unattended run of the `clean-hook-sessions` skill's script (`--older-than 28 --keep-n 50 --execute`), archiving then deleting old `bash-security-review` hook-check session transcripts. |

Each bundled job is a `BundledJob` entry in `lib/scheduler/bundled_jobs.py` — the single source
of truth both the installer and `ccst doctor` read, so the two can never disagree about what
should be registered. `ccst ccsched-jobs install` (dry run by default; `--apply` to register) is
idempotent and non-destructive: a missing job is registered, but an already-registered job whose
fields have since diverged from its bundled definition — hand-edited via `ccsched edit`, or
disabled via `ccsched disable` — is reported as **changed** or **disabled** and left untouched,
never silently overwritten. A bundled job you removed entirely with `ccsched remove` is reported
as **deleted** and never silently re-added on the next upgrade either — `--reinstall JOB_ID`
(repeatable) is the explicit override that brings one back. `ccst doctor` (and its own bundled
`ccst-doctor-drift-weekly` job) surfaces the changed/disabled states on an ongoing basis, not just
at install time, so drift introduced between runs of `ccst ccsched-jobs install` (e.g. at every
version upgrade, since it's one of `install-everything`'s five steps) doesn't go unnoticed until
the next manual re-run.

See [CHANGELOG.md](CHANGELOG.md) for a full version history. Follow-up work is tracked via Claude Code's persistent cross-session task list, not a repo file.

If you've ever tried to remember which `1f4a8b3c-...` UUID is the session where you were debugging that flaky test last Tuesday, or wondered which project burned through last week's Opus budget, this is for you.

## Installation

### Prerequisites

- **Python 3.11+** (3.12+ recommended)
- **The `claude` CLI on your `$PATH`.** Install it first via [the official Claude Code instructions](https://docs.anthropic.com/en/docs/claude-code/setup) and verify with `claude --version`.
- **`ccusage` (optional)** - if on `$PATH` (or in bun's global bin dir, `~/.bun/bin`), `claude-code-usage reconcile` cross-checks dollar totals against it. Skipped gracefully if missing. Needs `bun` to install; `ccst doctor` reports both under `deps:bun` / `deps:ccusage` and prints the install command. See the `analyse-cc-usage` skill's setup section.
- **`ripgrep` (optional)** - `ccs --contents` prefers `rg`; falls back to threaded Python `grep` if missing.

### Install and set up

**Easiest path — run the bundled script from a local clone:**

```sh
git clone https://github.com/raffishquartan/claude-code-session-tools.git
cd claude-code-session-tools
bash install-everything.sh
```

`install-everything.sh` installs the CLIs (via `uv` or `pipx`, whichever is
present), then symlinks the skills, merges the hooks, adds the `ccl` shell
function, and registers the inter-session-messaging block in `~/.claude/CLAUDE.md`.
It runs `ccst doctor` at the end so you can see the health check immediately. Re-running is safe — every step is idempotent.

> **Options:** `--from-source` reinstalls from the local clone rather than
> PyPI. `--upgrade` forces an upgrade of an existing install.

> **Note:** `install-everything.sh` does everything except one interactive step — adding broader
> CCST guidance to your global `~/.claude/CLAUDE.md` (session management, 8-digit gate, etc.),
> which must be run separately afterwards. See [Configure your global
> CLAUDE.md](#configure-your-global-claudemd) below.

> **After upgrading** (`uv tool install --reinstall`/`--upgrade`, or `pip`/`pipx` equivalents):
> nothing to do. The next `ccst` command notices that the installed version doesn't match the
> version your config was last synced to, runs `install-everything --apply` itself, and tells you
> on stderr that it did. See [Automatic install sync](#automatic-install-sync) below for the exempt
> commands, the `CCST_NO_AUTO_SYNC=1` escape hatch, and what happens when the sync fails.

**Manual path — step by step:**

```sh
# 1. Install the package (choose one)
uv tool install cc-session-tools          # recommended
# pipx install cc-session-tools           # alternative

# 2. Install bundled skills, hooks, the ccl shell function, the CLAUDE.md
#    messaging block and the scheduled jobs (idempotent — safe to re-run)
ccst install-everything --apply

# 3. Tell ccst where your sessions live (see Configuration below for what
#    each root means). Put this in its own file, NOT ccl.sh from step 2 —
#    ccl.sh is fully rewritten on every `ccst shell install --apply`, so any
#    hand edits to it are silently lost on the next upgrade.
cat > ~/.shellrc.d/env.sh <<'EOF'
export CLAUDE_SESSION_TOOLS_REPO_ROOT="$HOME/repos"
export CLAUDE_SESSION_TOOLS_PROJ_ROOT="$HOME/cc-claude-code"   # optional, see below
EOF

# 4. Verify everything is wired up
ccst doctor

# 5. Add CCST guidance to ~/.claude/CLAUDE.md (see Configure your global CLAUDE.md below)
#    This is required: without it, Claude Code sessions won't know to use CCST's
#    CLIs and skills, and the 8-digit gate won't have an action list to enforce.
```

`ccst shell install` writes the `ccl()` fragment but does not source it, and
neither does anything else write `~/.shellrc.d/env.sh` for you — your shell rc
must source `~/.shellrc.d/*.sh` — see [`ccst shell install`](#ccst-shell-install)
below for the loop to add if it doesn't already. Once it's sourced, open a new
shell (or re-source your rc file) to activate `ccl` and the two roots.

> **Installing from source (pre-release or offline):**
> ```sh
> git clone https://github.com/raffishquartan/claude-code-session-tools.git
> cd claude-code-session-tools
> uv tool install .
> ```

> **Installing from a local clone:** if you keep a local clone for development or
> to stay on the latest commit, refresh the global install with:
> ```sh
> uv tool install ~/repos/claude-code-session-tools
> ```
> **Do NOT run `uv tool install` from inside a git worktree.** That overwrites the
> global install's source pointer with the worktree path, which breaks all six CLIs
> when the worktree is deleted. Use `uv run pytest` to test inside a worktree, and run
> `uv tool install ~/repos/claude-code-session-tools` from outside the worktree after
> merging.

### Upgrade

```sh
# 1. Upgrade the package (choose one)
uv tool upgrade cc-session-tools          # recommended
# pipx upgrade cc-session-tools           # alternative

# 2. Optional — the next ccst command does this for you automatically
ccst install-everything --apply

# 3. Verify
ccst doctor
```

`ccst shell install --apply` rewrites the `~/.shellrc.d/ccl.sh` fragment in
place; re-source your shell rc file (or open a new shell) to pick up the
updated `ccl()` function:

```sh
source ~/.bashrc   # bash
source ~/.zshrc    # zsh
```

### Automatic install sync

`uv`, `pip` and `pipx` run no code after unpacking a wheel, so nothing at install time can wire a
newly-added skill or hook into `~/.claude`. Code is fine — skills symlinks and `ccst hooks run`
resolve into the tools path the installer reuses in place — but *registration* isn't: a hook added
in a newer version isn't in `settings.json` until `install-everything` runs, so it silently never
fires.

`ccst` closes that gap itself. Before dispatching any command, it compares the installed version
against the version your config was last synced to. On a mismatch it runs the five install steps
(skills, hooks, shell, CLAUDE.md, scheduled jobs), prints two lines to **stderr**, and then runs
the command you actually asked for:

```
ccst: install config is out of sync (installed 2.5.0, last synced 2.4.0) — syncing…
ccst: install config synced to 2.5.0.
```

- **Nothing is written to stdout**, so `--json` output and scripted callers are unaffected, and
  **your command's exit code is never changed** by the sync.
- **Exempt commands** (never trigger a sync): `ccst hooks run <verb>` (fires on every tool call in
  every open Claude Code session), `install-everything`, `doctor`, `repair`, `migrate`, and any
  `install`/`uninstall` verb — those are you driving install state by hand, possibly with your own
  `--target`, and a default-target sync underneath them would be self-contradictory.
- **`CCST_NO_AUTO_SYNC=1`** disables it entirely, for CI, bisecting, or any environment where
  `~/.claude` must not be touched.
- **If a sync fails** (for example `~/.claude/skills/<name>` exists as a real directory rather than
  a symlink), the full step output is printed to stderr, the failure is remembered, and it backs
  off for six hours rather than retrying on every command — printing one warning line each time
  instead. `ccst doctor` reports that state as a **FAIL**, since it will not recover on its own.
  Run `ccst install-everything --apply` to see the whole thing and fix it.
- **If you never run `ccst` by hand**, the bundled daily `pdata-verify-all` scheduled job does, so
  a machine syncs itself within about 24 hours with no user action.

## Configure your global CLAUDE.md

This is the final required setup step — not included in `install-everything.sh` because it is interactive. Without it, Claude Code sessions have no guidance to use CCST's CLIs or skills, and the 8-digit confirmation gate has no action list to enforce.

Add CCST-aware guidance to your global `~/.claude/CLAUDE.md` so Claude Code sessions know about the session-management tools and which actions require an 8-digit confirmation gate.

The easiest way is to run the bundled bootstrap prompt:

```sh
cd ~/repos/claude-code-session-tools && \
  claude -p "Check that you are executing with the claude-code-session-tools repository as your cwd. If you are not then exit. If you are then use this file as your prompt: docs/global-claude-md-bootstrap-prompt.md"
```

This prompt will:

1. Detect which CCST CLIs, skills, and hooks are installed.
2. Propose standard additions to your `~/.claude/CLAUDE.md` — pointers to `ccs`/`ccd`/`ccr`/`ccl`, guidance to invoke the bundled skills (`find-claude-code-session`, `move-session`, `list-empty-sessions`, `delete-sessions`, `analyse-cc-usage`, `generate-8digit-code`), and a section explaining the 8-digit confirmation hook.
3. **Interactively ask you** which classes of high-stakes action you want gated (push-to-remote, force-push, PR merges, branch deletion, financial transactions, sending external messages, etc.) and write your choices into a `## 8-digit gated actions` section.
4. Write the additions idempotently (re-running the prompt replaces the block, not appends).

If you prefer to edit `~/.claude/CLAUDE.md` by hand, the suggested additions are:

- Use `ccs` (or `ccl`) to list sessions, `ccr` to resume, `ccd` to start a new one — do not start new sessions inside the running one.
- When the user wants to find a prior session, invoke the `find-claude-code-session` skill.
- When the user wants to relocate or rename a session, invoke the `move-session` skill.
- When the user wants to clean up never-used sessions, invoke `list-empty-sessions` then `delete-sessions` (8-digit gated).
- When the user wants usage analytics, invoke the `analyse-cc-usage` skill.
- When you need an 8-digit confirmation code for a gated action, invoke `generate-8digit-code` — never invent a number yourself.
- Ask before pushing to remote, merging PRs, deleting branches, or taking other high-stakes actions — the 8-digit confirmation hook is the mechanism.

## Why bother?

Claude Code stores each session as a `~/.claude/projects/<encoded-cwd>/<uuid>.jsonl` transcript and exposes them through `claude --resume`. That works, but the picker shows untagged sessions in opaque order, the working files for a session sprawl into your repo root, and there's no built-in way to grep across past conversations or see where your tokens went.

These tools add:

1. **A tagged, dated session directory** under `<project>/cc-sessions/<YYYYMMDD>-<tag>/` with `working/` and `out/` subdirs - the convention Claude Code's [session memory](https://docs.anthropic.com/en/docs/claude-code/memory) hooks expect when you want scratch space and deliverables that don't pollute your repo.
2. **Resume-by-fragment** so you can type `ccr flaky` instead of scrolling through the picker.
3. **List and search** so `ccs` (no args) shows all local sessions newest-first, `ccl` wraps it for convenience, and `ccs --contents --global "GraphQL retry"` finds every conversation that mentioned it.
4. **Usage analytics** so `claude-code-usage query --since 2026-04-01 --group-by project,model` answers where the spend went.
5. **Skill wrappers** so the Claude Code agent can do all of the above on your behalf when you ask in natural language.

## Configuration: where do your sessions live?

`ccd` refuses to start a session if your current working directory isn't a direct child of one of your configured **session roots**. This sounds annoying but turns out to be a feature: it stops you from accidentally starting a session in `/tmp` or in `~`, and it lets `ccr`/`ccs` find sessions across your projects without you telling them where to look.

Roots are configured via two environment variables - both optional, but you'll want at least one. Put the `export` lines in their own file, e.g. `~/.shellrc.d/env.sh` (sourced automatically once you've done the [`ccst shell install`](#ccst-shell-install) rc setup) — **not** `~/.shellrc.d/ccl.sh`, which `ccst shell install --apply` regenerates from scratch on every run and will silently discard anything you add to it. `ccst doctor` prints this same guidance (with the exact `export` line to add) whenever a root is unset or points at a directory that doesn't exist.

### `CLAUDE_SESSION_TOOLS_REPO_ROOT` - the **loose** root

Point this at the directory whose direct children are your projects (the typical case is `~/repos`):

```sh
export CLAUDE_SESSION_TOOLS_REPO_ROOT="$HOME/repos"
```

A "session root" means: if `$REPO_ROOT/foo/` exists, then `cd ~/repos/foo && ccd my-tag` is allowed and creates `~/repos/foo/cc-sessions/20260509-my-tag/`. Sessions started two levels deep (`~/repos/foo/sub/`) are rejected unless you pass `--force`.

Under the loose root the only naming rule is **no spaces in the tag**. Tag suffixes can be anything else: `bugfix-7`, `redesign`, `try-out-thing`.

### `CLAUDE_SESSION_TOOLS_PROJ_ROOT` - the **strict** (namespaced) root

Pointing at this is opt-in. It's useful if you keep a separate directory for "Claude Code project" workspaces (think one folder per long-running theme, like `~/cc-claude-code/migration/`, `~/cc-claude-code/sandbox/`):

```sh
export CLAUDE_SESSION_TOOLS_PROJ_ROOT="$HOME/cc-claude-code"
```

Under the strict root, two extra rules apply:

1. **Project directory names** must match `[a-z0-9]+` - lowercase, no dashes, no underscores.
2. **Tag suffixes** must start with `<project-name>-` followed by a descriptive label.

So in `~/cc-claude-code/sandbox/`, `ccd sandbox-config-cleanup` is fine but `ccd config-cleanup` is rejected with a friendly error. The strict root also enables `ccd`'s [Levenshtein typo prompt](#typo-protection-strict-root-only): if you type `sandbex-foo`, it offers to correct it to `sandbox-foo`.

You can configure either, both, or neither. With neither set, you'll need `ccd --force` to start any session, and `ccr`/`ccs` won't find anything.

### Why two roots, and which should I use?

| | `REPO_ROOT` (loose) | `PROJ_ROOT` (strict) |
|---|---|---|
| Where you point it | A directory you already use for code, e.g. `~/repos` | A purpose-built directory for Claude Code workspaces, e.g. `~/cc-claude-code` |
| Naming conventions | None beyond no-spaces | Project name `[a-z0-9]+`, tag `<project>-<label>` |
| Typo protection | Off | On (Levenshtein-checked against project name) |
| Best for | Day-to-day work in existing repos | Long-running, themed Claude Code projects you want kept tidy |

Most users only need `REPO_ROOT`. Configure `PROJ_ROOT` later if you find yourself wanting tighter conventions for a specific subset of work.

## Session management CLIs

### `ccd` - start a session

```sh
cd ~/repos/myproject
ccd bugfix-flaky-test
# Creates  ~/repos/myproject/cc-sessions/20260509-bugfix-flaky-test/
#                                            working/
#                                            out/
# And launches `claude` with -n 20260509-bugfix-flaky-test (tagged display name).
```

Useful flags:

| Flag | What it does |
|---|---|
| `--dry-run` | Print what would happen (session dir, launch command) without creating anything or launching `claude`. |
| `--force` | Skip the root check and any naming-convention checks (escape hatch for one-off invocations outside your roots). |
| `--debug` | Enable verbose debug output (`CCX_DEBUG=1`). |

Anything after the tag is forwarded to `claude` verbatim, so `ccd my-tag --model opus` works.

### `ccr` - resume by fragment

```sh
ccr flaky        # resumes whichever session has "flaky" in its name
ccr 20260509     # resumes whichever session was started on that date
```

If multiple sessions match, `ccr` shows a numbered picker (1-9/0) if stdin is a TTY and there are 10 or fewer candidates; otherwise it prints them and exits. If exactly one matches, it execs `claude --resume <basename>` with the right working directory.

Useful flags:

| Flag | What it does |
|---|---|
| `--include-orphans` | Also consider sessions whose `cc-sessions/` directory is missing or has been cleaned up (resume by transcript UUID only). |
| `--debug` | Enable verbose debug output (`CCX_DEBUG=1`). |

### `ccs` - search and list

```sh
# List all sessions (no args → list mode)
ccs                                        # newest-first, current project
ccs --global                               # all configured roots

# Search
ccs flaky                                  # name search in current project
ccs flaky --global                         # name search across all configured roots
ccs "GraphQL retry" --contents             # full-text search of working/out files
ccs "GraphQL retry" --messages             # full-text search of JSONL transcripts
ccs "GraphQL retry" --contents --messages --global  # combined, all projects

# Filter
ccs flaky --since 2026-04-01               # only sessions from April 2026 onwards
ccs --emptiness only                       # only empty sessions (no user messages)
ccs --emptiness exclude                    # exclude empty sessions
ccs flaky --sort newest                    # explicit sort (default)
ccs flaky --sort oldest
```

Results are ordered newest-first by session start date by default. `--contents` shows one line of context around each match; `--messages` searches the Claude transcript JSONL files and surfaces matching turns. Every run prints a session-count footer on stderr: `ccs: searching N sessions (M empty, K hook) in <scope>`.

Useful flags:

| Flag | What it does |
|---|---|
| `--name` | Search session basenames (the default; explicit opt-in). |
| `--contents` | Search text files inside each session's `working/` and `out/` directories. |
| `--messages` | Search Claude transcript JSONL files in `~/.claude/projects/`. |
| `--global` | Search across all configured roots, not just the current project. |
| `--emptiness {only,exclude,any}` | Filter by whether a session has any user-typed messages. Default: `any`. |
| `--since DATE` | Only sessions started on or after DATE. Accepts `YYYYMMDD`, `YYYY-MM-DD`, `7d` (days ago), `2w` (weeks ago), `1m` (months ago). |
| `--before YYYYMMDD` | Only sessions started before DATE. |
| `--days N` | Only sessions started within the last N days. |
| `--sort {newest,oldest}` | Sort order (default: newest). |
| `--exclude-hooks` | Hide hook-security-check sessions from results. |
| `--json` | Output results as a JSON array. |
| `--null` | Output null-delimited basenames (for `xargs -0`). |
| `--debug` | Enable verbose debug output (`CCX_DEBUG=1`). |

### `ccl` - list sessions (shell function)

`ccl` is a shell function installed by `ccst shell install --apply`. It wraps `ccs` in list mode:

```sh
ccl              # list all sessions in current project, newest-first
ccl --global     # list across all configured roots
ccl --emptiness only  # list only empty sessions
```

Install writes `~/.shellrc.d/ccl.sh`; your shell rc must source `~/.shellrc.d/*.sh`
for it to take effect (see [`ccst shell install`](#ccst-shell-install)). Once
sourced, activate it with `source ~/.bashrc` (or open a new shell).

## Usage analytics CLI

### `claude-code-usage` - tokens and dollars by every dimension you care about

The CLI parses your `~/.claude/projects/**/*.jsonl` transcripts into a Pandas DataFrame (mtime-keyed Parquet cache means subsequent runs are fast), splits per-tool tokens evenly across `tool_use` blocks, and lets you slice the result.

Five subcommands:

| | What it does |
|---|---|
| `query` | Multi-dimensional filter + group-by, output as markdown / CSV / JSON. The workhorse. |
| `report` | Render a full multi-section markdown report (project / model / time-bucket breakdowns at once). |
| `children` | List child sessions (hook-security-review, subagent dispatches) of a given parent session. |
| `warm-cache` | Populate or refresh the Parquet cache without producing output. |
| `reconcile` | Compare our totals against [`ccusage`](https://github.com/ryoppippi/ccusage)'s authoritative figures, so we know the numbers are right. |

A few examples:

```sh
# Total spend last month, grouped by project (top 10 by cost)
claude-code-usage query --since 2026-04-01 --until 2026-04-30 --group-by project --top 10

# Where Opus tokens went this week, by session
claude-code-usage query --since 2026-05-04 --model opus --group-by session

# How often each MCP server gets used, across the last quarter
claude-code-usage query --since 2026-02-01 --group-by mcp --sort token_total

# Daily spend trend for one project
claude-code-usage query --project myproject --group-by day --format csv

# Full report of last calendar month
claude-code-usage report --since 2026-04-01 --until 2026-04-30

# Cross-validate against ccusage
claude-code-usage reconcile --since 2026-04-01
```

Run `claude-code-usage <subcommand> --help` for the full grammar. A few flags worth knowing:

- `--exclude-hooks` strips out the `bash-security-review.sh` hook sessions, which would otherwise distort per-session cost breakdowns by ~$1.60 each.
- `--include-children` (when grouping by session) folds child-session tokens and cost into the parent row.
- `--session-format {name,uuid,both}` controls how the session column renders - by display name (default), by UUID, or both.

## Bundled skills

The repo ships ten Claude Code skills, designed to be symlinked into `~/.claude/skills/`. They're thin wrappers around the CLIs so a Claude Code session can invoke them on your behalf in response to natural-language prompts.

Install all ten at once with `ccst skills install --apply` (see [Install and set up](#install-and-set-up-recommended-path) above).

### `find-claude-code-session`

Wraps `ccs`. Triggers on prompts like "find my session about X", "did I work on foo before", "what session was I in when Y". Constructs the right `ccs` invocation, escalates from local to global search if the local hit list is empty, and presents results as `ccr <fragment>` commands you can paste.

### `move-session`

Moves, renames, or move+renames a session directory while keeping the JSONL transcript resumable. Triggers on "move session to", "rename my session", "this session belongs in a different folder". Dry-run by default - you must pass `--execute` for any filesystem change. Validates source and destination against the same rules as `ccd`, copies the session directory tree, rewrites JSONL `cwd` fields to the destination path, and appends a tombstone record to the source JSONL so `claude --resume` on the old session explains where it went.

### `analyse-cc-usage`

Wraps `claude-code-usage`. Triggers on usage questions: "how much have I spent on Claude Code", "tokens used this week", "which project costs the most", "Opus vs Sonnet", "any spike in usage recently". Picks the right subcommand and flags, runs it, and summarises the result in plain English.

### `list-empty-sessions`

Wraps `ccs --emptiness only`. Triggers on prompts like "list empty sessions", "find sessions I never used", "which sessions are empty", "show abandoned sessions". Reformats the output with a count summary and two copy-pasteable follow-up commands: one `ccr <basename>` line to resume, and one `delete-sessions <basenames...>` line for bulk removal.

### `delete-sessions`

Permanently deletes one or more sessions. Triggers on "delete session", "remove empty sessions", "clean up sessions". Inputs must be explicit session basenames — the user or the `list-empty-sessions` skill must supply them. Pre-flight checks confirm each session exists and is not the currently running session. Dry-run by default; requires `--execute` plus an 8-digit confirmation code for actual deletion. Deletes the `cc-sessions/<basename>/` directory, the JSONL transcript, the `.tag` file, and optionally the `~/.claude/tasks/<encoded>/` task directory.

Note: the 8-digit confirmation in `delete-sessions` is an inline prompt (not a reuse of the `hooks.confirm_8digit` PreToolUse hook). The hook guards tool calls; the script guards its own execution.

### `reduce-persistent-context`

Measures the persistent context — everything loaded into every session before the user types anything (CLAUDE.md files, skill descriptions, MCP tool names, hooks, harness baseline) — attributes token cost per contributor, ranks reduction candidates by token-saved-per-risk, and applies approved reductions behind per-item 8-digit confirmation. Triggers on "reduce context", "what's eating my context window", "shrink persistent context", "audit my context footprint", "trim startup overhead". CLAUDE.md files and SKILL.md frontmatter are read straight from disk by `scripts/analyze_context.py`; only the harness system-prompt baseline is an estimate, flagged `(estimated)` in the report. See `skills/reduce-persistent-context/CALIBRATION.md` for how that estimate was derived and how to re-derive it if the harness changes.

### `context-override`

Silences the `context-window-warning` Stop hook's 150k/200k nudges entirely for the current session. Triggers on `/context-override`, "stop the context warnings", "silence the compact nag", "I know about the context, stop warning me". Runs `ccst context-override <on|off|status>` (default `on`); the flag is keyed to the session and does not persist once it ends.

### `generate-8digit-code`

Generates a cryptographically random 8-digit confirmation code via `secrets.randbelow` — never a model-invented number, which would be predictable and statistically biased. Triggers on any gated action needing a fresh code: `delete-sessions`'s `--execute` confirmation, the `confirm-8digit` hook asking for one, or constructing a "Respond with NNNNNNNN" gate in plain text yourself.

### `send-session-message`

Composes and sends a durable cross-session message via `ccmsg send`. Triggers on discovering something relevant to a different project, handing a sub-task to a better-placed session, or two sessions in the same project needing to coordinate. Disambiguates the three addressing modes (`--to-session`, `--to-project`, `--to-description`) and confirms with you when the recipient is ambiguous.

### `manage-recurring-cc-jobs-using-ccsched`

Translates a natural-language cadence request ("run my Grocery shop every other Sunday at 09:00", "check X every morning") into a validated `ccsched add` call. Triggers on "run X every day", "schedule a local job", "add a recurring job". Disambiguates `ccsched` (local recurring jobs, reconciled on session start) from `/schedule` (cloud cron agents) and `/loop` (in-session polling) before doing anything.

### `update-command-cache`

Curates the SHA-256 command cache the `bash-security-review` hook reads (`CCST_USE_COMMAND_CACHE=1`). Triggers on "update the command cache", "sweep the fires log for cacheable commands", "promote my recent claude-CLI safe fires". Reads recent `safe`-verdict fires from `telemetry.db`, identifies commands not yet cached, presents them for approval, and records approved ones. Also supports manual `--remove`/`--flip` on existing entries.

### `clean-hook-sessions`

Archives (tar.gz, verified) then deletes `bash-security-review`'s own hook-security-check session transcripts — those whose first user message begins "Review this shell command for security risks" — which otherwise pile up by the thousands and pollute `claude --resume`/`--continue`. Triggers on "clean up hook sessions", "archive old hook security sessions", or `--resume` being cluttered with security-check conversations. Dry-run by default; 8-digit gated for `--execute` (via `generate-8digit-code`). Also runs unattended weekly via the bundled `clean-hook-sessions-weekly` job (see [Scheduled-task catch-up](#scheduled-task-catch-up)).

### `compact-smart`

Drafts the compaction-preservation paragraph you'd otherwise ask Claude for by hand before `/compact`, then hands back the exact `/compact <paragraph>` command to run — it never invokes `/compact` itself (Claude Code excludes that command from what a skill can invoke). Triggers on `/compact-smart`, "give me a paragraph to pass to compact", "draft a compact instruction", "help me compact this session". Covers decisions and their rationale (especially mid-session corrections), file/PR/branch pointers, standing constraints, and outstanding tasks split into "Claude's next steps" vs. "the user's own to-dos" — then shows you the draft to confirm or edit (including dropping an unrelated thread) before finalizing. Refreshes the session's `working/WORKLOG.md` if one already exists (never creates one), which also clears the `worklog-guard` PreCompact hook's staleness gate for the command it hands back.

See `docs/design.md` for the full design and CLI contract.

## Inter-session messaging

`ccmsg` lets Claude Code sessions send durable, addressed messages to one another. Messages are stored as rows (the body itself as a TEXT column) in `ccmsg.db`, a SQLite (WAL mode) database under `~/.local/share/claude/` — overridable via `CCST_MESSAGES_ROOT` — auditable via `ccmsg list`/`ccmsg read` or any SQLite client. Each message carries a recipient (session tag, project name, or free-text description), a sender, a timestamp, and an optional list of attachment paths.

### `ccmsg` subcommands

| Subcommand | What it does |
|---|---|
| `send` | Compose and route a new message to a session, project, or description. |
| `deliver` | Sweep the store for messages addressed to this session and emit a compact digest; used by the delivery hooks. |
| `read` | Print the full body and metadata of one message by ID. |
| `list` | List messages in compact form (ID, recipient, status, subject). |
| `claim` | Claim a description-addressed message so no other session picks it up (first-claim-wins). |
| `archive` | Manually archive a message without reading it. |

### Delivery hooks

Two hooks drive automatic delivery without any extra steps:

- **`messaging-deliver` on `SessionStart`** — runs a full sweep of the message store when a session opens, injecting a digest of all pending messages as additional context.
- **`messaging-deliver` on `UserPromptSubmit`** — runs an incremental sweep before each prompt, picking up any messages that arrived since the last check.

Both hooks handle auto-read, read-receipts, first-claim-wins claims, and 14-day archival transparently.

Install both hooks with `ccst hooks install --apply` (they are included in the standard bundle).

### `send-session-message` skill

The `send-session-message` skill guides you through choosing a recipient, composing the message body, and confirming before `ccmsg send` is invoked. Useful when you want Claude to act as a dispatcher rather than constructing the `ccmsg send` command manually.

### `ccst claude-md install/uninstall`

`ccst claude-md install --apply` adds a managed proactive-messaging block to your global `~/.claude/CLAUDE.md`, telling every Claude Code session how to recognise and act on incoming message digests. `ccst claude-md uninstall --apply` removes it. Both commands are idempotent.

The `install-everything.sh` script runs this step for you, via `ccst install-everything --apply`, as part of the standard installation sequence.

## Scheduled-task catch-up

`ccsched` registers local recurring jobs in `ccsched.db` (SQLite, WAL mode,
under `~/.local/share/claude/`, overridable via `CC_SCHEDULER_DIR`)
and reconciles them on Claude Code session activity. Jobs run on a declared
cadence and are back-filled when missed (e.g. while the laptop was off), with
coalescing controlled per-job.

### Execution model

The `catchup` hook only reconciles (what is owed?), launches detached background
workers (`ccsched _run-job`), and surfaces previously-completed runs — job
commands never run on the session critical path, so a slow or numerous backlog
never blocks or slows session start. A per-job `O_EXCL` in-flight lock with
stale-holder reclamation ensures each job runs at most once at a time; there is
no global sweep lock, so a duplicate launch from two sessions is harmless (the
loser exits).

### `ccsched` subcommands

| Subcommand | What it does |
|---|---|
| `add` | Register a new job with a declared cadence and command. |
| `list` | List all registered jobs and their next-fire times. |
| `edit` | Edit a job field (cadence, command, coalesce, etc.) in-place. |
| `enable` / `disable` | Toggle a job on or off without removing it. |
| `remove` | Delete a job from the registry. |
| `rename` | Rename a job's id; its run state and ledger history carry over to the new id. Refuses while the job is running. |
| `run` | Run a job immediately (foreground; bypasses cadence). |
| `status` | Show recent ledger history for a job (or all jobs). |
| `sweep` | One-shot reconcile + launch from the shell. |
| `_run-job` | Internal: run one owed instance and record the result (called by the hook). |

### Cadence grammar

| Form | Meaning |
|---|---|
| `every:2h` | Every 2 hours, drifting from last run. |
| `every:@from=2026-06-01T09:00Z/2w` | Drift-free fortnightly anchored to a fixed epoch. |
| `daily@09:00` | Once per calendar day at 09:00 local time. |
| `weekly:mon@08:30` | Once per week on Monday at 08:30. |
| `monthly:15@07:00` | Day-of-month (e.g. the 15th) at 07:00. |
| `monthly:fri#2@07:00` | Nth weekday of the month (e.g. 2nd Friday). |

Cadences that land on the same calendar occurrence are coalesced per the job's
`coalesce` setting: `one` fires once for any backlog; `each` fires once per owed
instant.

### Delivery hooks

Two hooks drive scheduled catch-up without extra steps:

- **`catchup` on `SessionStart`** — reconciles, launches owed workers, and
  surfaces any previously-completed runs when a session opens.
- **`catchup` on `UserPromptSubmit`** — surfaces (reaps) completed runs and
  re-reconciles on a 60-second throttle, so a job launched at session start
  surfaces at the next prompt in the same session.

Both hooks are included in the standard bundle and installed by
`ccst hooks install --apply`. Surfacing is per-session (per-session cursor), so
each session sees each completed run exactly once. Failures never block the
session; every action is recorded to the shared `telemetry.db` (SQLite, under
`~/.local/share/claude/`, overridable via `CCST_HOOKS_DIR`) telemetry ledger —
query it with `ccst telemetry query`.

### `manage-recurring-cc-jobs-using-ccsched` skill

The `manage-recurring-cc-jobs-using-ccsched` skill translates natural-language
cadence requests ("run my Grocery shop every other Sunday at 09:00") into
validated `ccsched add` calls and disambiguates between:

- `ccsched` — local recurring jobs, runs off the session critical path.
- `/schedule` — cloud-hosted agents that run on a cron schedule.
- `/loop` — in-session polling that runs while the session is open.

### Bundled scheduled jobs

See [Bundled scheduled jobs](#bundled-scheduled-jobs-installed-via-ccst-ccsched-jobs-install)
above for the full list and `ccst ccsched-jobs install`'s drift-reporting behaviour.

### Registry

The registry lives in `ccsched.db` — created lazily on first `ccsched add`;
inspect it with `ccsched list`/`ccsched show <id>`/`ccsched status` or any
SQLite client (no longer hand-editable TOML). Every job declares a
`cadence`, `command` (argv), `coalesce` (`one`/`each`), optional `surface`
(whether to include in the digest), and optional `catchup_window` (how far back
to back-fill; default 7 days).

## Hook library (`hooks`)

The `hooks` Python package provides Claude Code hook implementations.
Install via `uv tool install cc-session-tools` or `pipx install cc-session-tools`
to make the hook library available. Hooks are invoked through `ccst hooks run <name>`.

### Modules

| Module | Hook event | What it does |
|---|---|---|
| `hooks.telemetry` | — | Writes rows to `telemetry.db` (SQLite, WAL mode, under `~/.local/share/claude/`); used by other modules. Query via `ccst telemetry query`. |
| `hooks.transcript` | — | Walks parent session transcript JSONL; shared by `confirm_8digit`. |
| `hooks.confirm_8digit` | PreToolUse | 8-digit confirmation guard for gated tools. |
| `hooks.cache` | — | SHA-256 command cache (SQLite, `command-cache.db` under `~/.local/share/claude/`); used by `bash_security_review`. |
| `hooks.bash_security_review` | PreToolUse | Tiered Bash security review with cache. |
| `hooks.marker_allow` | PreToolUse | Auto-approves a bare `touch` of a skill marker under `~/.cache/claude/markers/`; silent otherwise. |
| `hooks.markers` | — | Single source of truth for the skill-marker directory; shared by `confirm_8digit` and `marker_allow`. |
| `hooks.after_response` | Stop | `.last-active` sentinel for `ccs --order-by active`. |
| `hooks.worklog_guard` | PreCompact (manual) | Blocks `/compact` if the session's WORKLOG.md is stale (see [Worklog guard hook](#worklog-guard-hook)). |
| `hooks.session_tag` | **SessionStart** | Writes a `session_tags` row in `sessions.db` so `claude-code-usage` can map session UUIDs to `ccd` name tags (see [Session tag hook](#session-tag-hook)). |
| `hooks.last_screenshot` | UserPromptSubmit | Resolves the newest screenshot for the `>lss` token and injects its path (see [Last screenshot hook](#last-screenshot-hook)). |
| `hooks.messaging_deliver` | SessionStart + UserPromptSubmit | Sweeps `ccmsg.db` for messages addressed to this session and injects a compact digest as additional context (see [Inter-session messaging](#inter-session-messaging)). |
| `hooks.catchup` | SessionStart + UserPromptSubmit | Reconciles + launches scheduled jobs detached, then surfaces completed runs as a digest (see [Scheduled-task catch-up](#scheduled-task-catch-up)). |
| `hooks.context_window_warning` | Stop | Nudges toward /compact when the context window passes 150k/200k tokens; silenced by /context-override. |
| `hooks.model_info` | — | Model id → context window / price / display name lookup; used by `context_window_warning`. |

### Running hooks via `ccst hooks run <name>`

Hook scripts invoke the dispatcher via `ccst` rather than calling
`python3 -m hooks.*` directly. This means CCST only needs to be installed
via `uv tool install` or `pipx install` - the hook modules do not need to be
importable by the system Python. The shim contract is:

```sh
exec ccst hooks run <name> <<< "$INPUT"
```

Where `<name>` is one of:

| Verb | Module |
|---|---|
| `bash-security-review` | `hooks.bash_security_review` |
| `marker-allow` | `hooks.marker_allow` |
| `confirm-8digit` | `hooks.confirm_8digit` |
| `after-response` | `hooks.after_response` |
| `worklog-guard` | `hooks.worklog_guard` |
| `session-tag` | `hooks.session_tag` |
| `last-screenshot` | `hooks.last_screenshot` |
| `messaging-deliver` | `hooks.messaging_deliver` |
| `catchup` | `hooks.catchup` |
| `context-window-warning` | `hooks.context_window_warning` |
| `pending-migration` | `hooks.pending_migration` |
| `pending-rename` | `hooks.pending_rename` |

The dispatcher reads the event payload from stdin, calls the matching module's
`main()`, and propagates its exit code.

### Session tag hook

`hooks.session_tag` is a **SessionStart** hook that records a session's tag when it is created via `ccd <tag>`:

- Row written: a `session_tags` entry keyed by session UUID in `sessions.db` (SQLite, under `~/.local/share/claude/`, overridable via `CCST_SESSIONS_DIR`)
- Row content: the `ccd` name tag (e.g. `sandbox-add-uuid-for-better-usage-mapping`)
- If `CLD_SESSION_TAG` is not set (i.e. the session was not started by `ccd`), the hook exits silently.

Claude Code stores each session as `~/.claude/projects/<encoded-cwd>/<uuid>.jsonl`. The display name (set by `ccd` via `claude -n`) survives only in ephemeral PID files that disappear when the process exits. The `session_tags` row gives `claude-code-usage` and other tools a persistent, stable mapping from UUID to human name - so `--session-format name` shows `sandbox-add-uuid-for-better-usage-mapping` instead of `sess-8f3a2c1d`.

To migrate a legacy `.tag`/`.last-opened`/`.last-active`/doctor-mutes layout into `sessions.db`, run `ccst sessions migrate` (see the `sessions migrate` subcommand).

### Last screenshot hook

`hooks.last_screenshot` is a **UserPromptSubmit** hook that lets you refer to
your most recent screenshot with the token `>lss` ("last screenshot") instead of
finding and typing its path.

When a submitted prompt contains a standalone `>lss` token, the hook finds the
newest image in your screenshot directory and injects its absolute path as
additional context, with a note telling Claude how to decide whether you want it
read. The hook only ever injects **text** - the image enters context only if
Claude then `Read`s the path. So you can also talk *about* the feature
(`"what does the >lss hook do?"`) without an image being attached.

- **Token match:** `>lss` matches unless glued to a letter or digit. Matches
  `>lss`, `>lss?`, `(>lss is handy)`, `loss at >lss.`; does not match `>lssfoo`.
- **Selection:** newest `*.png` / `*.jpg` / `*.jpeg` by file mtime.
- **Staleness:** if the newest screenshot is older than 10 minutes, the injected
  note warns you to confirm it is the one you meant.

**Configuration (required):** set the `CCST_SCREENSHOT_DIR` environment variable
to the folder where your screenshots are saved - e.g. in the `env` block of
`~/.claude/settings.json`:

```json
"env": {
  "CCST_SCREENSHOT_DIR": "/path/to/your/Screenshots"
}
```

**Several directories** may be listed, separated by the platform path separator
(`:` on macOS/Linux/WSL, `;` on native Windows); the first one that **exists**
wins. This is for setups that sync `settings.json` verbatim across machines,
where the screenshot directory necessarily differs per machine:

```json
"env": {
  "CCST_SCREENSHOT_DIR": "/Users/you/Desktop:/mnt/c/Users/you/OneDrive/Pictures/Screenshots"
}
```

On the Mac the first path resolves; under WSL the first is missing so the second
is used. A single path behaves exactly as before, including when it does not
exist.

If `>lss` is used while `CCST_SCREENSHOT_DIR` is unset (or none of the listed
paths is a directory), the hook prints a visible warning to stderr telling you to
set it. The hook never blocks and always exits 0.

### Worklog guard hook

`hooks.worklog_guard` is a **PreCompact** hook, registered with
matcher `manual` only, that blocks `/compact` if the current session's
`cc-sessions/<date>-<tag>/working/WORKLOG.md` hasn't been touched in the last
hour. Compaction is the one moment where losing un-persisted progress is a
real risk, which is why this hook blocks rather than just warning like
`after-response` used to.

- **Only fires for `ccd`/`ccr` sessions** - it reads `CLD_SESSION_DIR` to find
  the session's own WORKLOG.md directly (no globbing across
  `cc-sessions/*`, so it can't pick the wrong session's file). Sessions
  started plainly via `claude` have no `CLD_SESSION_DIR` and are never
  blocked.
- **Only fires if a WORKLOG.md already exists** - it never forces you to
  create one, and never blocks automatic (non-`/compact`) compaction, which
  can happen mid-task in an unattended session with nobody present to react.
- **Escape hatch:** set `CCST_ALLOW_STALE_WORKLOG=1` to bypass the block for
  one `/compact`.

### Running modules directly (debugging only)

Each module is also runnable as a Python CLI if you want to bypass the dispatcher
and have `hooks` importable on `sys.path` (e.g. inside an activated venv,
or when installed via `uv tool install cc-session-tools`):

```sh
python3 -m hooks.telemetry log --help
python3 -m hooks.bash_security_review  # reads JSON from stdin
```

## Hook management CLI (`ccst`)

The `ccst` umbrella CLI provides hook and skill management, shell helper install, and system health checks.

### `ccst hooks install`

> You normally don't need this: `ccst install-everything --apply` runs it, and `ccst` runs that
> for you automatically after an upgrade. Use it directly for a custom `--source`/`--hook`/
> `--target`, or to dry-run one category on its own.

Brings `~/.claude/settings.json` into line with a source `settings.json`: adds
the hooks it is missing, and removes any entry naming a hook this build of CCST
cannot run. With no `--source`, auto-discovers the bundled
`config/hooks-bundle.json` and installs all thirteen default hooks.

```sh
# Dry run (default) - shows what would be added
ccst hooks install

# Write all bundled hooks
ccst hooks install --apply

# Install one specific hook from the bundle
ccst hooks install --hook session-tag --apply

# Install from a custom source file
ccst hooks install --source /path/to/custom-hooks.json --apply
```

Matching is by event type + matcher + command string; already-present hooks are
never duplicated. The target file is written atomically (`.tmp` swap).

The prune is what keeps an upgrade from stranding dead hooks. When a hook is
removed or renamed, its old `ccst hooks run <name>` entry is left behind in
`settings.json` — Claude Code goes on running it on every event it is bound to,
and nothing else ever rewrites that file. Running `ccst hooks install --apply`
after an upgrade clears them; `ccst doctor` FAILs on any that remain, naming the
`ccst hooks uninstall --hook <name> --apply` that removes one by hand. Entries
whose command is not `ccst hooks run <name>` belong to you, not CCST, and are
never touched.

### `ccst hooks uninstall`

Remove hook entries from `~/.claude/settings.json`. Dry-run by default.

```sh
# Show what would be removed
ccst hooks uninstall

# Remove all bundled hooks
ccst hooks uninstall --apply

# Remove one specific hook
ccst hooks uninstall --hook session-tag --apply
```

### `ccst hooks run <name>`

Run a Claude Code hook by name. See the table above for the supported names.

### `ccst context-override [on|off|status]`

Toggle the per-session flag that the `context-window-warning` Stop hook checks. The hook's
150k/200k nudges are always non-blocking - work continues either way; ON just silences the
nudge messages entirely instead of showing them. The flag is a `context_overrides` row in
`sessions.db` keyed by `$CLAUDE_CODE_SESSION_ID`; it does not persist once the session ends.
This is the CLI half of the `context-override` skill.

```sh
ccst context-override          # same as "on" - silence the warnings
ccst context-override off      # re-enable the warnings
ccst context-override status   # report the current state
```

### `ccst pdata readiness-scan`

A read-only scan of a project's CSV files for the mechanical blockers to a `ccst pdata init`
migration, used by the `pm-pdata-do-audit-and-prepare-to-migrate` skill and useful on its own:

```sh
ccst pdata readiness-scan --project myproject                 # compact Markdown report
ccst pdata readiness-scan --project myproject --format json   # machine-readable
ccst pdata readiness-scan --project myproject --path notes/ --findings-only   # one folder's findings
```

It reports ragged rows, empty/duplicate headers, mixed date formats, mixed `|`/`;` separators,
machine-specific paths, null-like placeholder strings, duplicate rows, comment rows, repeated
header rows, byte-order marks, CRLF line endings and unreadable files, plus a per-file inventory
and the columns that are unique on every row. Findings carry counts and row numbers, never cell
text, and a unique column is a fact rather than a recommended key. It exits 0 whenever the scan
ran (findings are not failures), and 2 when the project directory does not exist. It scans exactly
the CSVs `ccst pdata init` would classify.

### `ccst skills install`

> You normally don't need this: `ccst install-everything --apply` runs it, and `ccst` runs that
> for you automatically after an upgrade. Use it directly for a custom `--source`/`--target`/
> `--force`, or to dry-run one category on its own.

Symlink all bundled skills into `~/.claude/skills/`.

```sh
# Dry run (default) - shows what would be created or skipped
ccst skills install

# Write the symlinks (also repoints any stale symlink left by a previous install)
ccst skills install --apply

# Replace a non-symlink file/dir that's sitting at a skill's target path
ccst skills install --apply --force
```

### `ccst skills uninstall`

Remove skill symlinks from `~/.claude/skills/`. Refuses to remove non-symlinks
unless `--force`. Dry-run by default.

```sh
# Show what would be removed
ccst skills uninstall

# Remove all bundled skill symlinks
ccst skills uninstall --apply

# Remove one specific skill
ccst skills uninstall --skill move-session --apply
```

### `ccst shell install`

> You normally don't need this: `ccst install-everything --apply` runs it, and `ccst` runs that
> for you automatically after an upgrade. Use it directly for a custom `--fragments-dir`, or to
> dry-run one category on its own.

Write a `ccl()` shell function fragment to `~/.shellrc.d/ccl.sh` (or
`--fragments-dir`). ccst does not edit `~/.bashrc`/`~/.zshrc` directly — those
files may be managed by something else (e.g. chezmoi). Your shell rc is
responsible for sourcing the fragments directory:

```sh
for f in ~/.shellrc.d/*.sh; do [ -r "$f" ] && source "$f"; done
```

`ccl` has no effect until that loop (or equivalent) is in your `.bashrc`/`.zshrc`.
Idempotent — re-running overwrites the existing fragment, so `ccl.sh` is not a
safe place for your own hand-edits. Put personal exports (like the two
[session-root variables](#configuration-where-do-your-sessions-live)) in a
sibling file such as `~/.shellrc.d/env.sh` instead — the fragments directory
happily sources any number of `*.sh` files, only `ccl.sh` itself is managed.

```sh
# Dry run (default) - shows what would be added
ccst shell install

# Write the ccl() function
ccst shell install --apply
```

After running `--apply`, re-source your shell rc file to activate the updated `ccl()` function:

```sh
source ~/.bashrc   # bash
source ~/.zshrc    # zsh
```

### `ccst shell uninstall`

Remove the `ccl()` fragment file from `~/.shellrc.d/` (or `--fragments-dir`).

```sh
ccst shell uninstall --apply
```

### `ccst claude-md install`

> You normally don't need this: `ccst install-everything --apply` runs it, and `ccst` runs that
> for you automatically after an upgrade. Use it directly for a custom `--target`, or to dry-run
> one category on its own.

Add or update the inter-session-messaging block in the global `~/.claude/CLAUDE.md`. Idempotent — re-running replaces the existing block rather than appending.

```sh
# Dry run (default) - shows what would be added or replaced
ccst claude-md install

# Write the block
ccst claude-md install --apply
```

### `ccst claude-md uninstall`

Remove the managed messaging block from `~/.claude/CLAUDE.md`. Dry-run by default.

```sh
ccst claude-md uninstall --apply
```

### `ccst doctor`

Run a full health check: PATH for all six CLIs, env vars (`REPO_ROOT`/`PROJ_ROOT`),
`~/.claude/settings.json` JSON validity, expected hook registrations present,
skill symlinks correct and pointing at the installed source, whether your
config is in sync with the installed version (WARN if not — the next `ccst`
command fixes it; FAIL if an automatic sync already tried and failed, which
needs you), and version drift between installed `ccst` and the latest release
on PyPI.

```sh
ccst doctor           # checks everything, including PyPI version check
ccst doctor --no-pypi # skip the network version check (useful in CI)
ccst doctor --all     # also print OK checks (default: only WARN/FAIL)
```

By default only WARN/FAIL results are printed — a clean machine is otherwise dozens of `[OK]`
lines to scroll past. Use `--all` to see the full check list, including everything that passed.

Exit `0` if all checks are OK. Exit `1` if any check is WARN or FAIL.

### `ccst telemetry trim`

Prune old hook telemetry rows from `telemetry.db` (SQLite, under
`~/.local/share/claude/`).

```sh
# Remove rows older than 30 days, then delete the oldest until under 5 MB
ccst telemetry trim --max-age-days 30 --max-size 5
```

Trimming is a SQL `DELETE` over the `telemetry_events`/`catchup_events` tables
(no byte-size file rotation — that concept does not apply to a SQLite table).

Also runs automatically on a `telemetry-trim-weekly` `ccsched` job (`every:7d`,
`--max-size 10 --max-age-days 90`) — manual invocation is for tighter
one-off pruning, not required for routine upkeep.

### `ccst telemetry query`

Query `telemetry.db` directly instead of opening it with a raw `sqlite3` shell.

```sh
ccst telemetry query --hook bash-security-review --verdict suspicious --since 7d
ccst telemetry query --decision deny --limit 20
```

Filters on hook name (`--hook`), verdict (`--verdict`), decision (`--decision`),
and time range (`--since`), at minimum; `--limit` caps the row count. `--verdict`
and `--decision` are distinct columns and can be combined.

## How it interacts with Claude Code's task lists

Claude Code lets multiple sessions share a single task list if they all set the same `CLAUDE_CODE_TASK_LIST_ID` environment variable. `ccd` and `ccr` derive this from the project layout:

- If your cwd is a direct child of a configured root (e.g. `~/repos/myproject`), the task list ID is set to the project directory name (`myproject`). All sessions started in `~/repos/myproject` share one task list.
- If your cwd is anywhere else (or both env vars are unset and you used `--force`), no task list ID is set and the session gets a private task list.

This means you can pick up a task created in yesterday's session from today's session in the same project, without any extra setup.

Both `ccd` and `ccr` also unconditionally set `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` in the launched
session's environment. Claude Code >=2.1.233 hides the TodoWrite/TaskCreate/TaskGet/TaskUpdate/
TaskList tools by default on Opus 4.8, Sonnet 5, Fable 5, Mythos 5 and later unless this is set -
without it, the task list machinery above would be wired up but the tools that use it would be
invisible to the model.

## Typo protection (strict root only)

When you start a session under the **strict** (`PROJ_ROOT`) root, `ccd` checks whether your tag's first dash-separated term looks like a typo of the project directory name (Levenshtein distance ≤ 2):

```sh
cd ~/cc-claude-code/sandbox
ccd sandbex-fix-bug
ccd: 'sandbex' looks like a typo of project folder 'sandbox' (Levenshtein 1).
ccd: Start session with tag 'sandbox-fix-bug' instead? [y/N]
```

A second prompt fires if your first term is far from the current project name **and** far from every sibling project under `PROJ_ROOT` - in that case `ccd` offers to prepend the current project name. This behaviour is intentionally off under the loose root.

## Sessions on disk

Each session directory looks like:

```
cc-sessions/20260509-bugfix-flaky-test/
  working/      # scratch files, notes, WORKLOG.md - whatever you want
  out/          # deliverables you might keep or hand off
```

Add `cc-sessions/` to your project's `.gitignore` if you don't want session artefacts tracked.

## Development

```sh
git clone https://github.com/raffishquartan/claude-code-session-tools.git
cd claude-code-session-tools
uv sync --extra dev
uv run pytest
```

Tests run on Python 3.11, 3.12, and 3.13 (see `.github/workflows/ci.yml`). CI also
includes an `install-check` job that runs `uv tool install .` and verifies all six CLIs
start up correctly - the direct guard against the editable-install/worktree failure mode.

> **When working in a git worktree:** test your changes with `uv run pytest` or
> `uv run python -m cc_session_tools.cli.ccd` - do not run `uv tool install` from inside
> a worktree. After merging, run `uv tool install ~/repos/claude-code-session-tools`
> (or `uv tool install cc-session-tools` if installed from PyPI) to update the global
> install.

## Limitations and caveats

- Linux and macOS only. Windows is not tested; the tools assume POSIX paths and `os.execvpe`-style process replacement.
- The session-management CLIs shell out to `claude` via `os.execvpe`. If `claude` isn't on `$PATH`, `ccd` and `ccr` will fail with the standard "command not found" error.
- `claude-code-usage` reads from `~/.claude/projects/` and writes a Parquet cache under `~/.cache/claude-code-usage/parquet/` (overrideable via `--projects-dir` and `--cache-dir`). Pricing data is loaded from `data/pricing.json` shipped with the package, refreshed lazily from LiteLLM upstream with a 7-day TTL.
- The strict-root convention is opinionated. If you don't want it, just leave `CLAUDE_SESSION_TOOLS_PROJ_ROOT` unset.

## Licence

MIT - see [LICENSE](LICENSE).
