---
name: analyse-cc-usage
description: Analyse the user's Claude Code usage across projects, sessions, MCP servers, plugins, tools, time and models, in tokens AND dollars. Use whenever the user asks about their Claude Code usage in any way - "how much have I spent", "tokens used last week", "which project costs the most", "how much did Opus cost in April", "MCP usage by project", "compare Sonnet and Opus", "show my sessions in sandbox last month", "how often am I using the github plugin", "give me a usage report for the quarter", "what tools do I lean on", "any spike in usage recently", "which skill costs the most". Backed by the claude-code-session-tools repo at ~/repos/claude-code-session-tools (also on GitHub at raffishquartan/claude-code-session-tools). Reconciles token totals against ccusage so we know the numbers are right.
---

# analyse-cc-usage

Use this skill whenever the user asks anything about their Claude Code usage.
The CLI behind this skill (`claude-code-usage`) is the canonical source.
Run it behind the scenes and summarise the result in the chat - don't
make the user look at raw markdown tables unless they ask for them.

## When to use

Trigger phrases (non-exhaustive):

- "how much have I spent on Claude Code"
- "tokens used [yesterday|this week|in April|...]"
- "[which|what] project [costs the most|uses the most tokens|...]"
- "MCP usage by project"
- "Opus vs Sonnet usage"
- "show my sessions in <project> last month"
- "how often am I using the <plugin> plugin"
- "full usage report for [quarter|year|...]"
- "any spike in usage recently"
- "do I have any expensive sessions"
- "what tools am I leaning on"
- "which skill costs the most" / "cost per invocation of a skill"

If the user's question maps to one of those, invoke the CLI rather than
guessing or trying to read the JSONLs yourself.

## How to translate questions into CLI invocations

The CLI's grammar:

```
claude-code-usage query
  [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  [--project project:NAME|repo:NAME] [--session NAME_OR_UUID] [--model SUBSTR]
  [--mcp SERVER] [--plugin PLUGIN] [--tool TOOL]
  [--group-by D1,D2,...]
  [--format markdown|csv|json] [--top N] [--sort COL]
  [--session-format name|uuid|both]
  [--include-children]
  [--exclude-hooks]

claude-code-usage children <PARENT_SESSION>
  [--format markdown|csv|json] [--top N] [--sort COL]
```

`--include-children`: when grouping by session, add a cost breakdown showing
agent subagent activity and hook session costs. Two child types are handled:

- **Agent subagents** (the `Agent()` tool): their JSONL files record the
  parent's `sessionId`, so their costs are **already included** in `cost_usd`.
  `--include-children` adds `agent_cost_usd` (what fraction of `cost_usd` came
  from agent dispatches) and keeps the parent row visible.
- **Hook sessions** (bash-security-review): these have their own UUID and are
  billed separately. They are removed from the session list and their cost is
  folded into `child_cost_usd` on the parent row.

Added columns: `agent_cost_usd`, `child_session_count`, `child_token_total`,
`child_cost_usd`, `total_cost_usd` (= `cost_usd + child_cost_usd`).

**Important:** `query --group-by session` already includes agent subagent costs
in `cost_usd`. Do NOT add `agent_cost_usd` to `cost_usd` — that would
double-count. `agent_cost_usd` is a breakdown of cost already in `cost_usd`.

`--exclude-hooks`: strip `bash-security-review.sh` hook sessions
(classified as `initiation_type="hook-security-review"`) from all results
before grouping. Useful whenever you want per-session cost breakdowns without
the tiny ~$1.60 hook sessions distorting the totals. Use `--include-hooks`
(alias for the default) to make it explicit that hooks are included.

`--group-by` dimensions: `project, session, model, mcp, plugin, tool,
day, week, month, year`. Combine freely.

When grouping by `session`, the output column defaults to the human
display name set via `claude -n` / `ccd <tag>` (e.g.
`20260509-sandbox-test-claude-usage-skill`). Sessions whose name we
have never seen in `~/.claude/sessions/*.json` (the live registry, which
is ephemeral) are rendered as `sess-<uuid8>`. Pass
`--session-format uuid` to get the full UUID instead, or
`--session-format both` for a `session_name` + `session_id` pair.

`--session` filters accept either a name (full or case-insensitive
substring) or a UUID (full or 4+ char prefix), so users who think in
names don't need to look up UUIDs.

Recipes:

| User asks                                             | Run                                                                                       |
|-------------------------------------------------------|-------------------------------------------------------------------------------------------|
| "How much have I spent in the last week?"             | `claude-code-usage query --since "$(date -d '7 days ago' +%F)"`                           |
| "Tokens by project last week"                         | `claude-code-usage query --since "$(date -d '7 days ago' +%F)" --group-by project`        |
| "Opus vs Sonnet usage in April"                       | `claude-code-usage query --since 2026-04-01 --until 2026-05-01 --group-by model`          |
| "MCP usage by project for Feb / Mar / Apr by month"   | `claude-code-usage query --since 2026-02-01 --until 2026-05-01 --group-by project,mcp,month` |
| "Sessions in sandbox in April 2026"                   | `claude-code-usage query --project project:sandbox --since 2026-04-01 --until 2026-05-01 --group-by session` |
| "Top sessions in research by cost"                 | `claude-code-usage query --project project:research --group-by session`                        |
| "What's the UUID for the test-claude-usage session?"  | `claude-code-usage query --session test-claude-usage --group-by session --session-format both` |
| "Show today's sessions with UUIDs"                    | `claude-code-usage query --since "$(date +%F)" --group-by session --session-format both`  |
| "How much does opentabs eat in tokens?"               | `claude-code-usage query --mcp opentabs --group-by month`                                 |
| "Which native tools cost the most?"                   | `claude-code-usage query --group-by tool` then filter to kind=native in your summary      |
| "Full report for Q2"                                  | `claude-code-usage report --since 2026-04-01 --until 2026-07-01 --output cc-sessions/<tag>/out/usage-report.md` |
| "Are my numbers right?" / "Reconcile against ccusage" | `claude-code-usage reconcile --since 2026-04-01 --until 2026-05-01`                       |
| "Show session cost breakdown (interactive vs agents vs hooks)" | `claude-code-usage query --group-by session --include-children`              |
| "What did this session's agents / hooks cost?"        | `claude-code-usage children <session-name-or-uuid>`                                       |
| "Session cost breakdown excluding hook fires"         | `claude-code-usage query --group-by session --exclude-hooks`                              |

After running, summarise the headline figure(s) in chat in plain English.
For complex breakdowns, save the full table to the session's `out/`
directory and reference the path in the summary.

## What's in the data

Each row of the fact table is one billable assistant message and carries:
`ts, session_id, project_name (= basename(cwd)), model, input_tokens,
cache_creation_5m, cache_creation_1h, cache_read, output_tokens,
tool_calls, message_id, ...`. Token-to-tool attribution splits a
message's tokens evenly across its `tool_use` blocks; tool-call counts
are tracked separately as a more reliable metric.

**Parent/child session grouping (v0.3.0):** The parser classifies each
session as `regular`, `hook`, or `subagent` and infers a `parent_session_id`
where possible. Hook sessions (bash security-review checks) are linked to
their parent when the `bash-security-review.sh` hook was able to embed a
session-name prefix in the prompt - this only happens when exactly one
`cc-sessions/` directory exists at the time the hook fires. Use
`--include-children` with `--group-by session` to fold hook session
tokens/cost into the parent row; use `children <session>` to list a
parent's children individually.

**Session metadata columns (v0.5.0):** Two new session-level columns:
- `initiation_type`: `hook-security-review` | `prompt-file` | `interactive` |
  `unknown`. Classified from the first real user text block. Use
  `--exclude-hooks` to filter out hook sessions in any query.
- `is_sidechain`: `True` if any record in the session has `isSidechain=True`.

TODO: `--group-by initiation_type` is not yet implemented as a grouping
dimension but would allow breaking usage down by session initiation type.

`ccusage` is the canonical source of dollar figures. Our `cost_usd` is
a self-consistent estimate that may differ - the `reconcile` sub-command
shows both side by side. **Token counts are guaranteed to reconcile with
ccusage within 0.5%**.

Session display names are sourced from `~/.claude/sessions/*.json`
(live registry, set by `claude -n`/`ccd`) and merged into a persistent
on-disk cache at `<cache_dir>/session_names.json` so any name we ever
saw is preserved after the live record is pruned. **As of v0.5.0,
`warm-cache` also scans JSONL files for `custom-title` records** (written
when the user runs `/rename` in a session), so sessions whose PID file was
pruned before `warm-cache` ran will now be resolved correctly. UUID-only
fallback (`sess-<uuid8>`) covers sessions launched without `-n` that were
never renamed.

## Skill-level cost data (claude.ai/settings/usage, if available)

Some accounts show a per-skill invocation-count/cost breakdown at
`https://claude.ai/settings/usage` - detail the local JSONL parse can't
reconstruct (`claude-code-usage` tracks the generic `Skill` tool call,
not which skill was invoked). Not available on every account.

Check it on every invocation: open the page in a browser tab (needs an existing
authenticated browser session) and read it. If
a skills table is present, use it directly for skill-level questions. If
absent, fall back to `claude-code-usage query --tool Skill --group-by
...` and flag it as aggregate-only, not per-skill. Never merge either
source into `cost_usd` - present side by side, as `reconcile` does for
ccusage.

## Setup on a new machine

This block lives in the skill body (not the frontmatter / preview note)
so that it travels with the skill when it's deployed elsewhere.

The recipes above call `claude-code-usage` directly (not `uv run
claude-code-usage`). For that to work, the CLI must be on `PATH`. The
canonical install is via `uv tool install ~/repos/claude-code-session-tools`,
which builds a wheel from the local clone and drops shims into `uv tool dir
--bin` (typically `~/.local/bin`). Non-editable install means the source is
copied at install time - no fragile `.pth` pointer that breaks when a git
worktree is deleted.

> **WARNING:** Never run `uv tool install` from inside a git worktree. If you
> develop on a feature branch in a worktree and need to test the CLI, use
> `uv run` within the worktree instead. After merging a PR, run
> `uv tool install ~/repos/claude-code-session-tools` from any directory to
> update the global install.

```bash
# 1. Clone the repo
git clone https://github.com/raffishquartan/claude-code-session-tools.git \
    ~/repos/claude-code-session-tools

# 2. Install the CLI globally (puts ccd, ccr, ccs, claude-code-usage on PATH)
#    Install uv first if needed: https://docs.astral.sh/uv/getting-started/
uv tool install ~/repos/claude-code-session-tools
claude-code-usage --version    # should print the version
#    If tools are not found, ensure `uv tool dir --bin` is on your PATH
#    (run `uv tool update-shell` or add it to your shell rc file).

# 3. (Optional) project-local dev venv with test deps, for hacking on
#    the CLI. Not required for normal skill use.
uv sync --extra dev
uv run pytest    # all 350+ tests should pass

# 4a. Install bun (needed to install ccusage). Same command on macOS and Linux/WSL.
#     Linux/WSL: install `unzip` first (e.g. `sudo apt install unzip`), and install bun
#     inside the Linux environment - a Windows-side bun is not visible to WSL tools.
#     macOS alternative: `brew install oven-sh/bun/bun`.
curl -fsSL https://bun.sh/install | bash
bun --version

# 4b. Make bun's global bin dir (default ~/.bun/bin) resolvable on PATH, including in
#     non-interactive shells (hooks, scheduled jobs). The installer edits the rc file of the
#     shell you ran it from, which non-interactive shells often skip; also add it to
#     ~/.zshenv (zsh) or ~/.profile (bash):
#         export PATH="$HOME/.bun/bin:$PATH"
#     claude-code-usage also falls back to ~/.bun/bin ($BUN_INSTALL/bin) on its own, so
#     reconcile works without this; the PATH edit is what makes the `ccusage` command itself
#     (e.g. `ccusage blocks`) available.

# 4c. Install ccusage globally so reconciliation works
bun add -g ccusage
ccusage --version

# 5. The skill lives inside the claude-code-session-tools repo at skills/analyse-cc-usage/.
#    Symlink it to ~/.claude/skills/ so it is discoverable:
ln -s ~/repos/claude-code-session-tools/src/cc_session_tools/skills/analyse-cc-usage \
    ~/.claude/skills/analyse-cc-usage

# 6. Warm the cache (first run is the slow one)
claude-code-usage warm-cache

# 7. Sanity-check by reconciling against ccusage
claude-code-usage reconcile
```

**Existing machine that already has CCST:** `ccst doctor` reports `deps:bun` and `deps:ccusage`
(WARN when missing or not on `PATH`, with the exact fix). `ccst install-everything` runs doctor at
its end, so upgrading surfaces a missing install; CCST never installs bun or ccusage itself. Mute
with `ccst doctor --mute deps:ccusage` if you deliberately skip it.

The repo can also be sourced from GitHub directly (via the upstream
remote) if you don't want to clone it - see the README's "Install"
section for that path.

## Performance notes

The mtime-keyed parquet cache makes re-runs sub-second:

- Cold parse of a large `~/.claude/projects` (a few GB, thousands of files): ~10 s
- Warm with no changes: < 1 s
- Warm with a few new sessions since last run: ~3 s

Cache location: `~/.cache/claude-code-usage/parquet/` by default
(platformdirs user_cache_dir). Override with `--cache-dir`.

## Repo

- Local: `~/repos/claude-code-session-tools`
- GitHub: <https://github.com/raffishquartan/claude-code-session-tools> (public, MIT)
- Run `uv run pytest` after any change. The schema sanity check is the
  early warning if Anthropic ever changes the JSONL format.
