# Weekly project orchestration: `ccp`

`ccp <project>` (also `ccst orch <project>`) starts a weekly orchestration session for one project: it
changes into the project's directory, runs `ccd` there with the tag `<project>-orchestration`, and
gives the session a first message that tells it to read the project's `prompts/orchestration.md` and
run the `pm-do-project-weekly-orchestration` skill. The prompt file is the project's orchestration
profile (reading list, sources, budgets, standing rules); each project edits its own copy.

The examples use the placeholder projects `project-alpha` and `project-bravo`.

## Commands

| Command | What it does |
| --- | --- |
| `ccp [PROJECT]` | Start a session. Without a project, or with an unknown one, show the list and let you pick. `PROJECT` may be a unique prefix. |
| `ccp --dry-run [PROJECT]` | Run every check of a start and print what would be launched; create and launch nothing. |
| `ccp init PROJECT [--force]` | Write the default prompt. Never overwrites an edited file; `--force` replaces it after saving the old one. |
| `ccp status` | One row per project: last orchestration session and prompt state. |

`ccst orch ...` takes the same arguments. A project that is literally named `init`, `status` or
`start` is reached as `ccp start init`.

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

### 3. Write the default prompt for a project

```sh
ccp init project-alpha
```

This writes `project-alpha/prompts/orchestration.md` from the default shipped with the orchestration
skill. Running it again changes nothing and says so.

Check: `ccp status` shows the prompt state `present` for `project-alpha`.

If the project already keeps a profile in `orchestration-profile.md`, or names one in a line
`orchestration profile: <path>` in its `CLAUDE.md`, `ccp init` (and `ccp project-alpha`) refuse and name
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
ccp --dry-run project-alpha
```

Check: the output starts with `ccp dry-run:` and shows the project, the tag
`project-alpha-orchestration`, the session folder and the launch command; the exit code is 0. A dry
run fails with the same message a real start would give, and works with output redirected.

### 6. Start the session

```sh
ccp project-alpha
```

Check: `claude` opens in `project-alpha` and the first message names `prompts/orchestration.md` and the
skill. Afterwards `ccp status` lists the session folder under `last orchestration`. When `claude` exits
your own shell is back in the directory it was in: a command cannot change its parent shell's
directory.

## How it behaves

- Tag and folder: `ccd` adds today's date, so the folder is
  `project-alpha/cc-sessions/<yyyyMMdd>-project-alpha-orchestration`. The word `orchestrat` in the name
  is what the skill looks for to find the previous orchestration (it skips its own folder).
- A second session on the same day gets `project-alpha-orchestration-2`, then `-3`, to 20. The earlier
  one is then the "previous orchestration". Resume the first with `ccr project-alpha-orchestration`.
- A missing prompt: on a terminal `ccp` asks whether to create the default and start; without one it
  stops and names `ccp init`.
- Cancelling the list (blank, `q`, end of input) exits 0 with nothing started, so a wrapper cannot tell
  it from a session that ran and finished. Ctrl-C at the list or the question exits 130.
- A real start needs a terminal (stdin and stdout). The list needs stdin and stderr to be terminals;
  without them it prints the list and exits 2.
- `ccp status` counts an orchestration folder even when Claude Code has already deleted its transcript
  (it keeps them 30 days by default), and skips only a folder known to hold no user messages.
- `ccp init --force` keeps the old file's permissions on the new file and on the `.bak`, and saves the old file beside it as `orchestration.md.<yyyy.MM.dd-HHmm>.bak`.
- Exit codes: 0 done, dry run, cancelled; 1 an error (the table below); 2 usage or a choice needed with
  no terminal; 130 interrupted.

## Errors and fixes

Messages from this command start with `ccp:` (or `ccst orch:`); `ccd`'s start with `ccd:` and
argument errors with `usage:`.

| Message contains | Cause | Fix |
| --- | --- | --- |
| `[CST-ROOTS-CONFIG-ERROR]` | `CLAUDE_SESSION_TOOLS_PROJ_ROOT` unset, missing or a file | Set it to your projects directory (README, "Tell CCST where your projects live"). |
| `has no projects` | The root holds no folder `ccd` accepts | Create a project folder with a lower-case dashed name. |
| `is not a project` | Unknown name; also upper case, a path, a symlink out of the root or to another project, or shell characters | Pick from the list shown; the message names close names and where a link resolves. Names are lower-case. |
| `matches more than one project` | The prefix fits several projects | Type more of the name or pick by number. |
| `pick a project by name` | A choice is needed and there is no terminal (exit 2) | Name the project: `ccp project-alpha`. |
| `no valid answer` | Three unrecognised answers at the list (exit 2) | Run again and type a number, a name or `q`. |
| `init needs a project name` | `ccp init` without a project (exit 2) | `ccp init project-alpha`. `init` takes the exact name. |
| `has no prompt file` | `prompts/orchestration.md` is missing, you declined, or there is no terminal or it was a dry run | `ccp init project-alpha`, then edit it. |
| `is not a regular file` | The prompt path is a directory or a broken symlink | Replace it with a file, or fix the link. |
| `cannot be read` | The file's permissions forbid reading | `chmod u+r project-alpha/prompts/orchestration.md`. |
| `is empty` | The file is empty or only blank | Write the profile, or `ccp init project-alpha --force`. |
| `is larger than` | The file exceeds 65536 bytes | Trim it; link long background material instead of pasting it. |
| `already has a profile at` | An older profile exists (`orchestration-profile.md` or a `CLAUDE.md` line) and no prompt file | Move that file to `project-alpha/prompts/orchestration.md` yourself. |
| `is not a directory` | `prompts` is a file | Rename or remove it, then `ccp init`. |
| `cannot write` | The project folder or `prompts` is not writable, the disk is full, or the replace failed (the old file is kept) | Fix the permissions or space, then run `ccp init` again. |
| `refusing to write through a symlink` | `init` found `prompts` or the prompt file is a symlink | Replace the link with a real folder or file, or leave the shared file alone. |
| `tag check failed` | `ccd`'s rule rejects the tag (usually a project folder name `ccd` does not accept) | Rename the folder to lower-case letters, digits and single dashes. |
| `no free tag` | Twenty orchestration sessions already exist today | Resume one with `ccr`, or wait until tomorrow. |
| `claude is not on PATH` | Claude Code is not installed or not on `PATH` | Install it or fix `PATH`; `ccst doctor` shows the state. |
| `needs a terminal` | A real start from a pipe, cron or an editor task | Run it in a terminal; `--dry-run` works anywhere. |
| `validation failed` | `ccd` refused the launch (printed by `ccd`) | Follow `ccd`'s message; it names the fix. |
| `unrecognized arguments` | A typo or an extra argument (exit 2), for example `ccp status project-alpha` | See `ccp --help`. |
