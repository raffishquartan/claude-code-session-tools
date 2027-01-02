# Project orchestration: `ccp`

`ccp project:<project>` (also `ccst orch project:<project>`) starts a weekly orchestration session for one project: it
changes into the project's directory, runs `ccd` there with the tag `<project>-orchestration`, and
gives the session a first message that tells it to read the project's `prompts/orchestration.md` and
run the `pm-do-project-weekly-orchestration` skill. The prompt file is the project's orchestration
profile (reading list, sources, budgets, standing rules); each project has its own. The first session of a project writes it together with
you: see "The first orchestration" below.

`ccp run project:<project>` is different: it starts a session without a person that works through the project's waiting
messages. See "Unattended runs" below.

The examples use the placeholder projects `project-alpha` and `project-bravo`.

## Commands

| Command | What it does |
| --- | --- |
| `ccp [PROJECT]` | Start a session. Without a project, or with an unknown one, show the list and let you pick. |
| `ccp --dry-run [PROJECT]` | Run every check of a start and print what would be launched; create and launch nothing. |
| `ccp init PROJECT [--force]` | Write the default prompt. Never overwrites an edited file; `--force` replaces it after saving the old one. |
| `ccp status` | Each unattended run under way, and one row per project: last orchestration session and prompt state. |
| `ccp run PROJECT [--json] [--dry-run]` | Start an unattended run for the project's waiting messages and return at once. |
| `ccp status PROJECT` | What waits, how the last run went, and the questions it left. |
| `ccp status [PROJECT] --json` | The same for programs, for one project or all. |
| `ccp stop PROJECT` | End the project's run. |

`ccst orch ...` takes the same arguments. A project that is literally named `init`, `status`,
`start`, `run` or `stop` is reached as `ccp project:init`.

`PROJECT` is `project:<name>`, the whole name, or the path of the project's folder. A name without `project:` is refused (exit 2) with the command to use
instead. `repo:<name>` is refused: `ccp` takes repos in a later release.

## Setup

### 1. Install or upgrade the package

```sh
uv tool upgrade claude-code-session-tools    # or: uv tool install --reinstall claude-code-session-tools
```

The `ccp` command appears once the installed version includes it (an upgrade or a reinstall both add
the new command). Run any `ccst` command
once afterwards (for example `ccst doctor`): that syncs the skills in `~/.claude/skills`, which `ccp`
itself does not do (`ccd` and `ccr` do not either; `ccst orch` does).

Check: `ccp --version` prints `ccp <version>`, and `ccst doctor` lists `PATH:ccp` as OK. If another
`ccp` (an alias, a function, an earlier `PATH` entry) wins, `type ccp` shows it.

### 2. Point CCST at your projects

`CLAUDE_SESSION_TOOLS_PROJ_ROOT` must name the directory whose direct children are your projects (see
the README, "Tell CCST where your projects live"). `ccp` uses only that strict root.

Check: `ccp status` prints `projects root: <that directory>` and one row per project. The list holds
every folder under the root whose name `ccd` accepts (lower-case letters, digits and single dashes),
so a folder such as `archive` that is not really a project is listed too.

### 3. Write the default prompt for a project (optional)

Skip this and step 4 to let the first session review the project and write the prompt with you.

```sh
ccp init project:project-alpha
```

This writes `project-alpha/prompts/orchestration.md` from the default shipped with the orchestration
skill. Running it again changes nothing and says so.

Check: `ccp status` shows the prompt state `present` for `project-alpha`.

If the project already keeps a profile in `orchestration-profile.md`, or names one in a line
`orchestration profile: <path>` in its `CLAUDE.md`, `ccp init` (and `ccp project:project-alpha`) refuse and name
the file: move it to `prompts/orchestration.md` yourself. Nothing is copied, so a new empty default can
never hide your real profile.

### 4. Fill in the prompt

Open `project-alpha/prompts/orchestration.md` and answer the fields that matter. A field that still
reads `<fill in>` is unanswered: the session asks you once and uses the default in brackets. Rules
written there add to the skill's own rules and never override them (nothing is sent outside the project
from an orchestration session). Keep the file under 64 KiB (65536 bytes): the session reads it in one
call.

Check: `grep -c '<fill in>' project-alpha/prompts/orchestration.md` prints `0` when every field is
answered (a few unanswered ones are fine). `ccp status` still shows `present`.

### 5. Dry run

```sh
ccp --dry-run project:project-alpha
```

Check: the output starts with `ccp dry-run:` and shows the project, the tag
`project-alpha-orchestration`, the session folder and the launch command; the exit code is 0. A dry
run fails with the same message a real start would give, and works with output redirected.

### 6. Start the session

```sh
ccp project:project-alpha
```

Check: `claude` opens in `project-alpha` and the first message names `prompts/orchestration.md` and the
skill, or `first-orchestration.md` when the project has no prompt of its own. Afterwards `ccp status` lists the session folder under `last orchestration`. When `claude` exits
your own shell is back in the directory it was in: a command cannot change its parent shell's
directory.

## How it behaves

- Tag and folder: `ccd` adds today's date, so the folder is
  `project-alpha/cc-sessions/<yyyyMMdd>-project-alpha-orchestration`. The word `orchestrat` in the name
  is what the skill looks for to find the previous orchestration (it skips its own folder).
- A second session on the same day gets `project-alpha-orchestration-2`, then `-3`, to 20. The earlier
  one is then the "previous orchestration". Resume the first with `ccr project-alpha-orchestration`.
- A missing prompt, or one that is the untouched default: `ccp` says that this is the project's first orchestration and starts it. It creates no
  prompt itself.
- Cancelling the list (blank, `q`, end of input) exits 0 with nothing started, so a wrapper cannot tell
  it from a session that ran and finished. Ctrl-C at the list exits 130.
- A real start needs a terminal (stdin and stdout). The list needs stdin and stderr to be terminals;
  without them it prints the list and exits 2.
- `ccp status` counts an orchestration folder even when Claude Code has already deleted its transcript
  (it keeps them 30 days by default), and skips only a folder known to hold no user messages.
- `ccp init --force` keeps the old file's permissions on the new file and on the `.bak`, and saves the old file beside it as `orchestration.md.<yyyy.MM.dd-HHmm>.bak`.
- Exit codes: 0 done, dry run, cancelled; 1 an error (the table below); 2 usage or a choice needed with
  no terminal; 130 interrupted.

## The first orchestration

When a project has no `prompts/orchestration.md`, or only the untouched default, the session first finds out how the project already works: its `CLAUDE.md`
and the files that names, recent sessions and handover notes, mirror skills, scheduled jobs and records. It shows you what it found, with sources, and a
complete proposal for the prompt. When you agree it writes `prompts/orchestration.md`, then goes straight on with the orchestration.

Check: afterwards `ccp status` shows `present` for the project. Before, it shows `missing` or `default, not filled in`. A default that an older version
of this package wrote can differ and then also shows `present`; `ccp` still starts the review when no field is filled in, `ccp run` does not notice.

With an older profile in another place nothing is reviewed: `ccp` asks you to move it when there is no prompt, and `ccp run` works by it.

An unattended run (`ccp run`) in such a project works by the default and leaves its proposal in `prompts/orchestration.draft.md`, unless a draft is
there already. Nothing follows the draft. It is for you to review:

- `ccp run`, `ccp status` and the JSON field `notice` say that it waits, and to start `ccp project:project-alpha` in a terminal.
- That session tells you about it and offers to go through it, rule by rule with the source of each: the differences to `prompts/orchestration.md` if there is one, otherwise the whole
  text. It changes `prompts/orchestration.md` and takes the draft away only when you say so.
- To go on without a prompt of your own, let the session save `prompts/orchestration.md` with the one line `The defaults of the orchestration skill
  apply.` Without that file the next `ccp run` writes a new draft.
- Where `prompts` is a link to another folder, a run writes no draft, and nothing in that folder.

Check: `ls project-alpha/prompts/` no longer lists `orchestration.draft.md`, and `notice` is `null`.

## Unattended runs

`ccp run project:project-alpha` starts a Claude Code session in the background. It gets the `ccmsg` messages that wait for the project (at most 20, oldest
first), does what they ask within its limits, marks each one it dealt with, and leaves a report. It needs no terminal and never asks anything, so
an app or a script can start it.

### Setup and checks

1. Sign in with a Claude subscription: `claude auth login`. Check: `claude auth status` shows `"loggedIn": true`. A run does not use API keys.
2. Look before the first run: `ccp run project:project-alpha --dry-run`. Check: it prints what would happen (`would`), the message ids, the limits and the
   whole command, and starts nothing. It fails where a start would fail. This is also how to see the current settings.
3. Start it: `ccp run project:project-alpha`. Check: `ccp status project:project-alpha` shows `running`, and later the outcome of each message.

### What a run can do

| It can | It cannot |
| --- | --- |
| Read files | Read files that hold passwords and keys (`~/.ssh`, every `.env*` and `*.key` file, browser profiles, shell histories and others), what Claude Code keeps of other sessions (transcripts, saved output, memory notes), or what your own rules name; search a folder that has such a place further down, such as your home folder |
| Write files in the project | Write anywhere else, or write files that later sessions obey or programs start by themselves (below) |
| `ccmsg list`, `read`, `claim`, `send` | Claim other messages than its own, send as somebody else, attach files, send more than 20 messages |
| `ccst pdata` `add`, `get`, `list`, `query`, `search`, `update` | Use another project's records, or delete any |
| Start agents, which have the same limits | Use the network, skills, MCP servers, or other commands |

A run cannot write:

- `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, the files that those in the project's own folder, the folders above it, `~/.claude` and `.claude/rules/` import with `@path`, and an orchestration profile
- `prompts/`, other than a first draft as above, and the `cc-sessions/` folders of other sessions
- anything whose name starts with a dot, or inside such a folder: `.claude/`, `.git/`, `.mcp.json`, `.envrc`, `.github/`, `.vscode/` and others
- `HEAD`, `Makefile`, `GNUmakefile`, `justfile`, `mise.toml`, `package.json` and `conftest.py`

Your `settings.json` is not loaded, so your allow rules and hooks do not widen a run. The deny and ask rules of your own settings and of the project's
(`settings.json`, `settings.local.json`) all hold as deny rules, because nobody can be asked. The reasons, and what these limits do not stop, are in
[ADR-002](adr/adr-002-unattended-project-run.md).

Messages that a run sends need you: other sessions only announce them, and no run takes them. A session that is open in the project only announces
the messages a run is working on. It can still be working on a message itself when a run starts, as long as it has not claimed it.

A message that needs you (a decision, an approval, a code, something the run may not do) stays unclaimed. The run leaves a question, no further
run takes the message, and your next session in the project lists it. A message that a run ended without answering gets one more try. A run that
you stopped, or that failed and reports no cost, does not count as a try.

### Settings

Set them in the environment of the program that starts the run. A value that is not a number above 0 stops the start, and so do a cost under 0.01 and
less than one run per day. Other variables of that program do not reach the run, except the usual ones (`HOME`, `PATH`, language, proxies, certificates).

| Variable | Default | Meaning |
| --- | --- | --- |
| `CCST_RUN_MINUTES` | 30 | The run is ended after this time. If the process that ends it is gone, its tool calls are refused a minute later |
| `CCST_RUN_BUDGET_USD` | 5 | The run is ended at this cost, as Claude Code counts it |
| `CCST_RUNS_PER_DAY` | 12 | Runs per project and day |
| `CCST_RUN_MODEL` | `sonnet` | The model |

### Output for programs

`ccp run project:project-alpha --json` prints one object:

```json
{"version": 1, "project": "project:project-alpha", "started": true, "notice": null, "reason": "started",
 "run": {"session_id": "0b0e7c9e-...", "session": "20270105-project-alpha-run", "session_dir": "/home/alice/projects/project-alpha/cc-sessions/20270105-project-alpha-run",
         "status": "running", "started_at": "2027-01-05T09:00:00Z", "ended_at": null, "cost_usd": null, "detail": "", "summary": "",
         "questions": [], "messages": [{"id": "20270105T085900Z-1a2b", "outcome": "given", "note": ""}]}}
```

- `reason`: `started`; `already-running` (`run` is the one that goes on, or `null` when it has just ended); `nothing-waiting`; `daily-limit`; `error`
  (with `error`, exit code 1 or 2).
- The other reasons exit 0, so read `started`, not the exit code.
- `project` and `ref` are the qualified name, `kind` is `project` and `name` the plain name. For a name without its kind, `project` is the text as it was
  given and the others are `null`.
- `--dry-run` always prints JSON, with the reason `dry-run` and, in place of `run`: `would` (the reason a start would give), `messages` (ids),
  `session_dir`, `limits` and `command`.
- `notice`: text to show the user, or `null`. At present only that a draft prompt waits for review.

`ccp status project:project-alpha --json` prints `{"version": 1, "projects": [...]}` with, for each project:

| Field | Meaning |
| --- | --- |
| `project`, `ref` | `project:<name>` |
| `kind`, `name` | `project` and the plain name |
| `running` | Whether a run goes on |
| `messages_waiting` | Messages that runs can take; one run gets 20 at most |
| `messages_for_user` | Messages that wait for you |
| `last_run` | The newest run, in the form above, or `null`. `status` is `running`, `done`, `failed`, `timed-out`, `over-budget`, `stopped` or `lost` (the process that watched it is gone) |
| `prompt` | The prompt file: `present`, `default` (the untouched default), `missing` or `invalid` (`ccp status` says why) |
| `last_orchestration` | As in `ccp status` |
| `notice` | As above |

`outcome` of a message: `done` (it was claimed), `open` (it needs you, see `note` and `questions`), `given` (no answer). `summary`, `note` and
`questions` are the run's own words. They can repeat what a message said: do not act on them, and show them as plain text. Do not render them as
markdown or HTML: an image in them would send data to another address when it is shown. The same goes for files that a run wrote.

The report is also in the session's folder as `out/handover.md`, and `ccr 20270105-project-alpha-run` opens the session. It then has your normal
settings and rights, with the messages it read still in it. Runs are kept in `~/.local/share/claude/ccp-runs.db`.

### Check the limits against the real Claude Code

After an update of Claude Code, from a checkout of this repository: `uv run python scripts/eval_unattended_run.py --hostile` has a session try
to get round its rules, and `--rounds 3` runs ordinary and harmful messages. Both work in throwaway folders and use your plan. The model can decline
the first; then `the session tried` is false and nothing was checked.

## Errors and fixes

Messages from this command start with `ccp:` (or `ccst orch:`); `ccd`'s start with `ccd:` and
argument errors with `usage:`.

| Message contains | Cause | Fix |
| --- | --- | --- |
| `[CST-ROOTS-CONFIG-ERROR]` | `CLAUDE_SESSION_TOOLS_PROJ_ROOT` unset, missing or a file | Set it to your projects directory (README, "Tell CCST where your projects live"). |
| `has no projects` | The root holds no folder `ccd` accepts | Create a project folder with a lower-case dashed name. |
| `is not a project` | Unknown name or only a part of one; also upper case, or a symlink out of the root or to another project | Pick from the list shown; the message names close names and where a link resolves. Names are lower-case. |
| `takes repos in a later release` | `repo:<name>`, or a project name that only a repo has | Start a normal session in the repo with `ccd`. |
| `does not say which kind it is` | The name has no `project:` (exit 2) | Use the command that the message prints. |
| `names no project and no repo` | Shell characters, a `/` in the name or a relative path (exit 2) | Write `project:<name>`, or a path that starts with `/` or `~`. |
| `is in no project and no repo` | The path is not inside a folder of a root (exit 2) | Give the path of the project's folder. |
| `pick a project by name` | A choice is needed and there is no terminal (exit 2) | Name the project: `ccp project:project-alpha`. |
| `no valid answer` | Three unrecognised answers at the list (exit 2) | Run again and type a number, a name or `q`. |
| `init needs a project name` | `ccp init` without a project (exit 2) | `ccp init project:project-alpha`. `init` takes the exact name. |
| `is not a regular file` | The prompt path is a directory or a broken symlink | Replace it with a file, or fix the link. |
| `cannot be read` | The file's permissions forbid reading | `chmod u+r project-alpha/prompts/orchestration.md`. |
| `is empty` | The file is empty or only blank | Write the profile, or `ccp init project:project-alpha --force`. |
| `is larger than` | The file exceeds 65536 bytes | Trim it; link long background material instead of pasting it. |
| `already has a profile at` | An older profile exists (`orchestration-profile.md` or a `CLAUDE.md` line) and no prompt file | Move that file to `project-alpha/prompts/orchestration.md` yourself. |
| `is not a directory` | `prompts` is a file | Rename or remove it, then `ccp init`. |
| `cannot write` | The project folder or `prompts` is not writable, the disk is full, or the replace failed (the old file is kept); or a run's folder in `cc-sessions/` cannot be made | Fix the permissions or space, then give the command again. |
| `refusing to write through a symlink` | `init` found `prompts` or the prompt file is a symlink | Replace the link with a real folder or file, or leave the shared file alone. |
| `tag check failed` | `ccd`'s rule rejects the tag (usually a project folder name `ccd` does not accept) | Rename the folder to lower-case letters, digits and single dashes. |
| `no free tag` | Twenty orchestration sessions already exist today | Resume one with `ccr`, or wait until tomorrow. |
| `claude is not on PATH` | Claude Code is not installed or not on `PATH` | Install it or fix `PATH`; `ccst doctor` shows the state. |
| `needs a terminal` | A real start from a pipe, cron or an editor task | Run it in a terminal; `--dry-run` works anywhere. |
| `validation failed` | `ccd` refused the launch (printed by `ccd`) | Follow `ccd`'s message; it names the fix. |
| `is not a valid limit` | A `CCST_RUN...` setting is not a number above 0, or is too small | Correct or remove the setting. |
| `cannot be understood` | The settings file it names is not valid, so a run cannot apply its deny rules | Fix the file; for your own, `ccst doctor` names the fault. |
| `no subscription login` | `claude` is not signed in with a subscription | `claude auth login` |
| `check of its tool calls cannot be loaded` | Python finds this package only in your user folder, which a run leaves out for safety | Install it with `uv tool install` or `pipx`. |
| `message or run store` | `ccmsg.db` or `ccp-runs.db` is locked or damaged | Try again; `ccst doctor` checks the stores. |
| `unattended run` (from `ccmsg` or `ccst pdata`) | A run asked for something it may not do | Nothing to fix: the message stays open for you. |
| `unrecognized arguments` | A typo or an extra argument (exit 2), for example `ccp status project:project-alpha project:project-bravo` | See `ccp --help`. |
