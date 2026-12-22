## Decisions

### 1. One grammar, one code path: `lib/orch.py`, two entry points

`ccp` is `cc_session_tools.cli.ccp:main`, a `[project.scripts]` entry next to `ccd` and `ccr`. `ccst orch`
is dispatched before argparse (as `move-session` is) to the same `orch.cli(argv, prog=...)`, with a
help-only stub subparser so `ccst --help` lists it. Grammar: `[start] [PROJECT]`, `init PROJECT
[--force]`, `status`, plus `--version` and `--help`. A first argument that is not `init`, `status` or
`start` is part of a start command, so `ccp project-alpha` works. A project literally named `init`,
`status` or `start` is reached as `ccp start init`. Alternative rejected: a required `start` verb
(more typing than `ccd`).

Auto-sync: `ccst orch` calls `install_sync.ensure_synced(noun="orch", verb=None)` first, as
`_cmd_move_session` does (`ccst.py` main dispatch precedes argparse, so `update_check.maybe_notify`
is never reached: there is no update notice). `ccp` does not sync, as `ccd` and `ccr` do not; the
first `ccp` after upgrading therefore runs before any `ccst` command has synced `~/.claude/skills`.
The first message names the prompt file explicitly, so a session on a stale skill copy still works;
the guide tells the user to run any `ccst` command once after upgrading. Tests set
`CCST_NO_AUTO_SYNC=1` and, for the dispatch test, replace `ensure_synced` (as
`tests/test_ccst_main_gate.py` does) to assert `noun="orch"`.

### 2. Launch: chdir, then `ccd` in the same process; no shell function

A process cannot change its parent shell's directory, and does not need to: `ccd` and `ccr` already
`os.chdir` and `execvpe` `claude`, which inherits the directory. `ccp` does `os.chdir(project_dir)` and
calls `ccd.main([tag, message], now=now)`, so every `ccd` rule (roots, strict tag, session folder,
hooks environment, task-list id) applies unchanged and there is one launcher. The user's shell stays
where it was when `claude` exits; the guide says so. `ccd.main` gains an optional keyword `now` so the
date prefix `ccp` used to choose the tag and the date `ccd` uses cannot differ across midnight.

Tests inject a launcher callable into `orch`; the default launcher is chdir plus `ccd.main`. Tests of
the default launcher use `monkeypatch.chdir` and an autouse fixture that replaces `ccd.launch_claude`,
so no test can exec `claude`, and `HOME` and `CCST_SESSIONS_DIR` point into `tmp_path`.

### 3. Projects: valid direct children of the strict root only

The list is the direct children of `roots.require_proj_root()` that are directories, whose name matches
`rules.PROJECT_NAME_STRICT_RE`, and whose resolved path is a direct child of the root with the same
name (`resolved.parent == root` and `resolved.name == name`). A symlink to elsewhere, or to another
project (`project-alpha -> project-bravo`, which `ccd` would treat as project-bravo), is therefore not
listed; naming it reports why. Listing only regex-valid names also keeps control characters from a
directory name out of the terminal. `CLAUDE_SESSION_TOOLS_REPO_ROOT` is not used: orchestration is a
strict-root concern, as the session-output index is. Folders that are not projects (`archive`,
`tmp`) are listed too, since nothing marks a project; the guide says so.

### 4. Name handling: select from the list, never build a path from input

The argument loses one trailing `/` (tab completion), must be only `[a-z0-9-]`, and is then looked up in
the list: an exact name wins, else a unique prefix (`ccp project-a` works when only one project starts
with it). Ambiguous or no match: complain (with the matching names, or the close names by Levenshtein
distance up to 2, and a lower-case hint for upper-case input), then the chooser. The path is
`root / <name from the list>`: no input text is ever joined into a path. Nothing is passed through a
shell. `init` takes the exact name only (a write command does not guess) and, for an unknown name,
prints the complaint and the list and exits 2 with or without a terminal; it never uses the chooser.

### 5. Chooser, terminals and Ctrl-C

`lib/picker.pick_from_list` asserts 1 to 10 labels, so it is not reused. `choose_project(names,
read_line)` prints a numbered list on stderr and reads a line: a number, an exact name or a unique
prefix selects; blank, `q` or end of input cancels (exit 0, nothing created, like `ccdapi`'s cancelled
menu; a wrapper cannot tell it from a finished session, and the guide says so); anything else says why
and asks again, three tries, then exit 2. The chooser and the create-the-default offer need stdin and
stderr to be terminals (the prompt text goes to stderr: with `2>/dev/null` the user would answer
blind). Otherwise the complaint and list go to stderr, nothing is read from stdin, exit 2. Ctrl-C
(`KeyboardInterrupt`) in the chooser or the offer prints a newline and exits 130, no traceback.
No projects at all: say so, name the root, exit 1.

A real start needs stdin and stdout to be terminals: `ccd` execs interactive `claude`, which fails
unhelpfully from cron, a pipe or an editor task. Otherwise exit 1 ("needs a terminal"). `--dry-run`
is exempt.

### 6. The prompt file

Fixed path `<project>/prompts/orchestration.md`. Start refuses with its own message (exit 1) when the
file is missing (see 7), is not a regular file after following symlinks (a broken link counts), cannot be
opened, is empty or whitespace only, or is larger than 64 KiB (`MAX_PROMPT_BYTES = 65536`; the session
reads it with the Read tool, which returns about 25,000 tokens, roughly 100 KiB, per call, so 64 KiB is
what one read reliably holds; the error gives the size). Boundary: 65536 bytes passes, 65537 fails.
Symlinks are not refused: the session reads the file with the user's own rights, so a link is not a
trust boundary, and one prompt shared between projects by a link is legitimate. The launcher never
puts file content in the message.

### 7. Missing prompt, and projects that already have a profile

Before offering or creating anything the command looks for a profile in the older places the skill
reads: `orchestration-profile.md` in the project root, or a line `orchestration profile: <path>` in the
project's `CLAUDE.md` (a line naming `prompts/orchestration.md` itself does not count). If one exists,
start and `init` stop with exit 1 and say where it is and that the file must be moved to
`prompts/orchestration.md` by the user; there is no automatic copy and no default is created, because a
new unfilled default would otherwise shadow the real profile.

Otherwise, on a terminal, start asks `Create the default at prompts/orchestration.md and start? [y/N]`;
`y` writes it as `init` does and continues, anything else exits 1; without a terminal exit 1 naming
`ccp init <project>`. Never silent, because a file the user never saw would then count as "the
project's prompt" forever. Starting straight after creating is fine: the skill asks once for fields
still marked `<fill in>`.

### 8. `init` and re-runs

`init PROJECT` writes the default text with `<project>` replaced (`str.replace`, so braces and percent
signs in the text are untouched). The new file is created with exclusive create (`open(path, "xb")`),
no check-then-write race. If the file exists, `init` leaves it untouched, says whether it is
byte-identical to the default ("unchanged") or edited ("exists, left as is"), and exits 0: re-running is
harmless and an edit is never overwritten. `--force` copies the old file to
`orchestration.md.<yyyy.MM.dd-HHmm>.bak` (the filename date format rule; created exclusively, a
numbered suffix `-2`, `-3` if that name is taken) then replaces it through a temporary file and
`os.replace`. Every write path (new file or `--force`) first runs the existing-profile check from 7,
and refuses a `prompts` that is a symlink or not a directory, and a target that is a symlink (it would
write through the link). `init` with no project is a usage error (exit 2); there is no chooser.

### 9. The default prompt: a new skill reference, one source

`references/profile.md` today is a description of fields, not prompt text. A new
`references/default-prompt.md` holds the default: an opening paragraph, then one heading per profile
field with the marker `<fill in>` and the default in brackets. `orch` reads it from the bundled skills
directory with `Path(__file__).resolve().parent.parent / "skills"` (not by importing `cli/ccst.py`),
so the shipped skill and the command cannot drift.

Skill changes (the earlier idea that the skill needed none was wrong, see 10):

- Precedence. `prompts/orchestration.md` is the profile when present and filled in (at least one field
  no longer reads `<fill in>`); otherwise the older locations apply exactly as today (a file named in
  the project CLAUDE.md, then `orchestration-profile.md`); with none, ask once.
- An unedited `<fill in>` marker means the field is unanswered: ask once, apply the bracketed default.
- Saving answers: to `prompts/orchestration.md` when the profile lives there; the CLAUDE.md naming
  line is needed only for a profile saved elsewhere.
- Rules written in the prompt file add to the skill's standing rules and never override them (for
  example "never send anything outside the project").

### 10. Tag, the skill's own folder, and the same-day collision

`ccd` always prefixes the date, so the session folder is `yyyyMMdd-<tag>`. The requested
`<project>-orch-<yyyyMMdd>` is realised as `ccd` tag `<project>-orchestration`. `orchestration`, not
`orch`, because the skill finds the previous session by the substring `orchestrat`.

That same convention makes the skill find itself: `ccd` creates `cc-sessions/<today>-<tag>/` before
`claude` starts, so the newest folder matching `orchestrat` is the session now running (a first run
would find exactly one candidate, itself, and report a gap of 0 days). Fix: SKILL.md step 2 excludes
this session's own folder (`$CLD_SESSION_DIR`, which `ccd` sets; failing that the folder for this
session's tag), pinned in `tests/test_weekly_orchestration_skill.py` and in the skill spec. `status`
applies the same rule: it skips the folder named by `CLD_SESSION_DIR` when set and any folder whose
session has no user messages (`sessions.is_empty_session`), so a just-created scaffold is never shown as
the last orchestration.

Collision: one shared helper, `sessions.session_name_taken(project_dir, session_name)`
(`cc-sessions/<name>` exists and the session has user messages), is used by `ccd` and by `ccp`, so the
refusal rule is not copied. If the base tag's folder is taken the tag becomes `<project>-orchestration-2`,
`-3`, to 20, then an error. An empty leftover is reused, as `ccd` does; like `ccd`, a session whose hook
never recorded a transcript looks empty and is reused. The tag rule is checked up front with
`rules.check_session_init(project_dir, tag)` on the base tag, before any chdir or prompt. The earlier
same-day session becomes the "previous orchestration" of the later one, which is right. Resuming is
`ccr`'s job; the note printed on a suffixed start names it.

### 11. First message

One argv element: `Read prompts/orchestration.md (this project's orchestration prompt), then run the
pm-do-project-weekly-orchestration skill (/pm-do-project-weekly-orchestration) for this project.` The
path is relative because the session's directory is the project. A constant: no project name, home path
or user text is interpolated.

### 12. Status

`ccp status` and `ccst orch status` print the projects root, then one row per project: name, the last
orchestration session folder (decision 10 rule: newest `yyyyMMdd-*` folder whose name contains
`orchestrat`, not this session's own, not empty), or `-`, and the prompt state (`present`, `missing`,
or `invalid: <reason>`, from the same checks as start; last because its text varies in length). A project with an older profile and no prompt
file shows `missing (profile at <where>)`. Read-only; extra arguments are a usage error. There is no
database; this is the query command.

### 13. Exit codes

0: success, dry run, `init` of an existing file, a cancelled chooser. 1: an error with a fix (roots
unset, no projects, no prompt, invalid prompt, existing profile elsewhere, `claude` missing, no terminal
for a start, `ccd` validation failure, no free tag). 2: usage (bad arguments, `init` without or with an
unknown project, a choice is needed and there is no terminal, three bad chooser answers). 130:
Ctrl-C at the chooser or the offer.

### 14. `--dry-run`

Runs every check a real start runs, in the same order (project, tag rule and collision, prompt state
including a missing prompt reported as exit 1 with no offer, existing profile, `claude` on `PATH`),
except the terminal requirement; then prints the project, prompt state, tag, session folder, launch
command (`shlex.join`) and message, and creates and launches nothing. Because the tag rule is checked
by `rules.check_session_init` in both paths, a dry run cannot succeed where the launch would be refused
by `ccd`.

### 15. Doctor and the installed-command lists

`ccst doctor`'s CLI-on-PATH loop (`lib/doctor.py`) gains `ccp`, so a missing shim after an upgrade
without `--reinstall` is a FAIL; `ccp --version` therefore works. The README install line and "Other
commands" line, the repo CLAUDE.md shim list and the guide name `ccp`. A user alias or an earlier PATH
entry named `ccp` would win over the shim; `ccst doctor` cannot see that, and the guide's error table
says to run `type ccp`.

## Attacks tried (and the answer)

| Attack | Result |
|---|---|
| Name with shell metacharacters: `x; touch f`, `$(id)`, backticks, newline | Fails the `[a-z0-9-]` filter, then matches nothing in the list; "not a project" path. Launch is an argv list, no shell anywhere. Test per sample. |
| Name that is a path: `../project-bravo`, `/abs`, `a/b`, `.`, `..`, empty, `project-alpha//` | Same. One trailing `/` is stripped, nothing else. No input text is joined into a path. |
| Name that is a flag: `--force`, `-h` | argparse takes it as an option. |
| Name `init` / `status` / `start` | Reserved verbs; `ccp start init`. In the error table. |
| Directory name with escape codes in the projects root | Not listed (regex), never printed. |
| Project dir that is a symlink to elsewhere, or to another project | Not listed; naming it says where it resolves. |
| Prefix attack: `project-a` when `project-alpha` and `project-bravo` exist | Unique prefix resolves to the list entry; ambiguous prefix is reported, never guessed. `init` is exact-only. |
| Prompt file huge, `/dev/zero` symlink, FIFO | Size from `stat` before any read; not a regular file is refused; at most 64 KiB is read. |
| Prompt file unreadable, empty, whitespace | Own error each, with the fix. |
| Prompt text tries to override rules or inject into the message | The message never contains file content; the skill is told the file cannot override its hard rules. |
| Existing real profile elsewhere, then `ccp project` and `y` | No offer: refused with the location; no default created, so nothing shadows it. |
| Run twice the same day | Second start gets `-2`; first session's folder untouched; second session's skill excludes its own folder and sees the first. |
| First ever run | The skill excludes its own folder, so "none found" and it asks for the gap start date. |
| No terminal (cron, pipe, hook) | Never reads stdin. Chooser needed: list on stderr, exit 2. Real start: exit 1. Dry run works. |
| `2>/dev/null` at the chooser | Stderr not a terminal: treated as no terminal (exit 2), never reads blind. |
| Ctrl-C in the chooser or offer | Exit 130, no traceback. |
| `init` race (two at once) | Exclusive create: one wins, the other reports "exists, left as is". |
| `init --force` twice in one minute | Backup name taken: numbered suffix, never overwritten. |
| `init` through a symlinked `prompts` or target | Refused; nothing written through the link. |
| Midnight between choosing the tag and `ccd` | `now` is passed to `ccd.main`, one clock. |
| Root unset or a file | The `RootsConfigError` text, exit 1. |
| `claude` not on `PATH` | Checked in real and dry runs before chdir; exit 1. |
| More than 10 projects | Own chooser, no 10-item limit. |
| Braces or percent signs in a project's text | Default text built with `str.replace`, tested. |

## Declined review findings

- L6 (non-project folders in the list): kept as is and documented; there is no marker that makes a
  folder a project, and `ccd` accepts any regex-valid folder.
- Resume instead of a numbered tag: rejected, a second same-day session is a legitimate request and
  `ccr` resumes.
- M5's suggestion to make cancel exit non-zero: declined; exit 0 matches `ccdapi`, documented.

## Risks / trade-offs

- The default prompt is a template, so a first run on an unedited default makes the session ask the
  profile questions once. That is the skill's designed fallback.
- `ccst orch` runs the install-sync check before launching (`ensure_synced` never raises and may take
  a few seconds after an upgrade); `ccp` does not, like `ccd`. Both are as `move-session` versus `ccd`.
- The tag `<project>-orchestration` is longer than `-orch`; chosen because the skill's substring is
  `orchestrat`, with the self-exclusion fix in 10.
