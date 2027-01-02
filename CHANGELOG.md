# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [7.1.0] - 2027-01-02

`ccst upgrade` does what it left to you, and [approval from your phone](docs/approve-from-your-phone.md) has a setup command and a summary that the gate writes. While
approval from the phone is off, nothing about codes changes.

### Upgrading

`uv tool upgrade claude-code-session-tools`, then `ccst upgrade` in a terminal of your own, from any 6.x or 7.0.0. It asks before each change of your files and jobs. Nothing else has to
be typed, and no job has to be paused. [docs/upgrade-to-7.0.0.md](docs/upgrade-to-7.0.0.md) begins with the short path and says what is left for you, and why.

### Changed - `ccst upgrade`

- In a terminal it asks about each line of your global `CLAUDE.md`, of the files it imports and of copies, about each scheduled job with a bare name, and whose a shared task
  list is, and then makes the change. Until now it only listed them. Copies are kept. In a session or job it asks nothing and lists them as before.
- It turns on again a job that was suspended because the records waited.
- A skill that quotes the marks of a managed `CLAUDE.md` block is corrected with the other files. It was taken for a copy of the global `CLAUDE.md`.
- A name that is both a project and a repo is corrected to the project in a command that takes only projects, also by `ccst names rewrite`.

### Changed - approval from the phone

- **More reaches your phone.** Up to 7.0.0 recipients, message text and commands were never sent. A request now holds the session's name, a summary of
  what the calls do, the session's own reason and the code. The gate writes the summary itself, from the calls, in at most 200 characters, and it can hold
  a recipient, an amount, a subject, a command and the start of a text. Text from the call is in double quotes; only the rest is the gate's. The phone no
  longer shows an identifier to compare.
- **The service must speak the new interface**: `request_approval` takes `ref`, `digits`, `session`, `summary`, `context` and `actions`. `code`, `project` and
  `tools` are gone. Update the service first: an older one refuses the request, and a typed code still works.
- At most 10 calls can be approved on the phone with one code. `ccst gate wait` refuses more, and a line that the gate does not come to again from the
  call itself. The call is kept in `gate.db` for a day, and dropped when the gate is next used after that.
- `ccst gate wait` takes the gate's variables from `~/.claude/settings.json` and managed settings only. If yours are set in the shell or a project, move them.
- With the `gate-config` kind on, these need a code too: `ccst gate` with a variable of the gate, `HOME` or `PATH` set on the same line, and Python on the
  command line that changes the gate's records.
- `ccst gate offer` refuses a tool name with other characters than letters, digits, `_`, `.` and `-`.
- The token is read from `~/.config/ccst/ccst-gate-broker-token-file` when `CCST_GATE_BROKER_TOKEN_FILE` is not set. Only the URL and the key turn the service on.

### Added

- `ccst gate setup-phone`: asks for the address and public key of your approval service, checks them and the token file, shows the change of `~/.claude/settings.json`, and sends a
  test request. `ccst upgrade` offers it until you set it up or answer `n`. It is optional, and runs only in a local terminal that Claude Code did not start, not over SSH.
- With the `gate-config` kind on, a session needs a code to run that setup, and to give it or `ccst upgrade` to a program that does more than read, such as `ssh`, a terminal app or `uv run`.
- `ccst gate wait --context TEXT`: why the calls are needed. The phone shows it after `Session says:`.
- A code typed in the conversation closes the request on the phone. A request is also withdrawn when you say something else after the offer, or do not answer.
- The final states `cancelled` and `approved_via_terminal`. Neither approves anything.
- `ccst gate log --asked` lists what was sent to the service.

## [7.0.0] - 2027-01-02

### Breaking - what to do

- **After the installation run `ccst upgrade`**, from any 6.x. It does all of this in the right order, asks before it changes a file of yours, and says what is
  left. Steps, the way back and errors: [docs/upgrade-to-7.0.0.md](docs/upgrade-to-7.0.0.md).
- **Every command refuses a name without `project:` or `repo:`**: `ccst pdata list --project alpha` exits 2, reads and changes nothing, and prints the whole
  command to use instead (both, when a project and a repo have the name). Correct your `CLAUDE.md` files, prompts, skills, scripts and scheduled jobs:
  `ccst names rewrite` does the instruction files and `ccst names check` lists the rest. See "Names of projects and repos" in the README.
- **`ccp` takes whole names only.** `ccp alp` for `project-alpha` no longer works. Write `ccp project:<name>`, or `ccp` alone and pick from the list.
- **Record stores are in `project-db/projects/<name>.db`**, and backups of `ccst pdata init` in `pdata-backups/projects/`. The first
  `ccst`, `ccp`, `ccd` or `ccr` after the installation moves the stores, after a backup, when nothing is in the way. Until then commands that need the records are
  refused. An older version cannot use a moved store. Change a script that opens the file by its path.
  A refused command exits 4, so that a scheduled job that could do nothing is reported as failed.
- **`project` in JSON output is `project:<name>`** (`ccst pm due`, `ccst pm overview`, `ccp run`, `ccp status`; new in `ccst projects list`). A program that needs the
  plain name reads `name`.
- **Messages are stored with the kind** of the recipient and the sender, also those of earlier releases: the name itself never changes, so the way
  back restores it. Where the kind of a sender is not certain, it is shown as `alpha (kind not recorded)`. A `ccmsg` of an earlier release can no longer send to a name.
- **Mutes of one result of `ccst doctor` have the kind in their name**: `pm:records:project:alpha` instead of `pm:records:alpha`. Existing ones are
  changed for you. Mutes made with `--project` or `--repo` are as before.
- **The task list of Claude Code that `ccd` and `ccr` set is `project--<name>` or `repo--<name>`**, so that a project and a repo of one name no longer share one. Your
  lists get the new name, after a copy, at the next `ccd` or `ccr` in their folder when no session is open there. An older `ccd` begins an empty list. `ccst upgrade`
  names a list that two folders shared: only you know whose it is. A script that sets `CLAUDE_CODE_TASK_LIST_ID` itself needs the new id: `ccd --dry-run <tag>` shows it.
- `claude-code-usage query --project` counts one folder. Sessions of a folder of that name in another place are in no `--project` query any more.

### Added

- `ccst upgrade`, with `--dry-run` and `--write-texts`. It can be run again at any time and goes on where something is left.
- `ccst names migrate` moves only the records and messages. `ccst names rollback` puts them and the task lists back for 6.26.1, with everything recorded since.
  Both are dry runs without `--write`.
- `ccst doctor` FAILs for records and messages that are not in the form of 7.0.0 (`migration-to-7.0.0:names`), and a new session is told.

### Changed

- `ccst names rewrite --write` changes nothing while the records wait, or while a `ccst` older than 6.24.0 is on the PATH.
- `ccst names check` no longer says that a store of format 3 is in the way: it moves as it is, and `ccst pdata migrate-uuid` finds it.
- An unattended run reaches the records of its own folder only, also when a repo and a project have the same name.
- `ccp status` without a project names the unattended runs under way.
- The lock that keeps two runs of a job, or of the installation, apart is now the kernel's. Two processes could both take one that was just made or left behind.
- The path of a project, or of a folder inside it, works wherever a name does, when it starts with `/` or `~`.

Ids of records, published dumps, message folders and session names are as in 6.x.

## [6.26.1] - 2027-01-02

### Fixed

- `ccst names rewrite` changes nothing after a quote, bracket or backtick that never closes, or after a code fence indented by four, and lists the
  command that holds it.
- A very large or deeply nested file no longer stops or slows `ccst doctor`: it is read up to a limit, and the line from which on it is not checked is
  given.
- `ccst names check` does not say that a name has no folder while a root cannot be read.

## [6.26.0] - 2027-01-02

### Added

- `ccst names check` lists what is in the way of 7.0.0, which will refuse names without `project:` or `repo:`: record stores, free space, messages,
  mutes, scheduled jobs and instruction files. It changes nothing and exits 1 when something is in the way. In a job it reports every bare name, also
  behind another program such as `timeout`. It says which files it does not read.
- `ccst names rewrite` puts `project:` or `repo:` before the names in the CCST commands of your `CLAUDE.md` files, prompts and skills. It shows a diff unless
  `--write` is given, saves a copy of each file first, and `--undo <time>` takes a run back. A name that is not certain is listed and not changed. It
  never edits your global `CLAUDE.md`. **Rewrite a file that machines share only when each has 6.24.0 or later.** See "Write names with their kind" in the README.
- `ccst doctor` WARNs about instruction files with names without their kind (`names:stale-texts`), records without a project folder (`names:no-folder`, can
  be muted for one project) and names that differ only in case (`names:case`).

### Fixed

- A store whose name starts with a dot, such as the `._` files of macOS, no longer stops `ccst projects list`.

### Changed

- Every command that CCST prints or ships (hooks, errors, hints, skills, the `CLAUDE.md` sections, the documentation) gives names as `project:<name>` or
  `repo:<name>`, quoted where the shell needs it. Commands for the 3.x version in the record id migration stay plain, because it knows no other form.

## [6.25.0] - 2027-01-01

### Added

- **git now ignores the files that CCST makes in projects and repos**: `cc-sessions/`, record dumps, migration archives and logs, prompt drafts and
  `.worktrees/`. `ccst install-everything` and this upgrade put a block into your global git ignore file, keep a copy of the old file and change no other line.
  `CCST_GIT_IGNORE=0` turns it off and `ccst git-ignore uninstall --apply` removes the block. Files that git already tracks stay tracked.
  **`git clean -fdX` deletes ignored files, your session notes included.** See "Check what git ignores" in the README.
- If a repository of yours commits `.pdata-db-dump/`, the upgrade names it with the line to add to its `.gitignore`. It also names folders it could not check.
- `ccst git-ignore install` and `ccst git-ignore uninstall`, dry run unless `--apply`.
- `ccst doctor` FAILs when the block is missing or old (`git:ignore`) and WARNs when a repository reads another ignore file, when git tracks files the block
  names, and when that could not be checked (`git:ignored-but-tracked`).
- `ccd` and `ccdapi` print one line when git does not ignore `cc-sessions/` in the folder a session starts in.

### Changed

- The skill `generate-8digit-code` no longer names pushing a branch and merging a pull request as cases that need a code. They need one only when the
  hook asks.

## [6.24.0] - 2027-01-01

### Added

- **Every command with a project argument takes `project:<name>` and `repo:<name>`**, so a project and a repo may have the same name. `ccmsg` and
  `ccst doctor --repo` still take paths. See "Names of projects and repos" in the README.
- `ccst projects list [--json]` shows every project and repo with its qualified name, its folder and whether it has records.
- JSON output of `ccst pm due`, `ccst pm overview`, `ccp run` and `ccp status` has the new fields `ref`, `kind` and `name`.
- `ccst doctor` reports stores and project folders with `:` in their name (`pdata:store-names`).

### Changed

- A name without its kind works as before, and the command prints one line on stderr with the qualified command. A later major version will refuse such names.
  Commands that hooks, `ccst doctor`, messages and skills show still have bare names; they work in this version.
- `claude-code-usage query --project <name>` counts every folder of that name, as before, and now says so. `project:<name>` and `repo:<name>` count one.
- `ccmsg send --to-project` refuses a name that is in neither root. It used to store the message where no session would get it.
  `--to-partition` still sends without a folder. With missing or wrong session roots a name is refused too, as a path already was.
  A bare name is also refused when the projects root cannot be read: the message used to go to a repo of that name.
- `ccst pdata` makes no store or folder for a name that nothing has while the projects root or the repos root cannot be read, or the repos root is set and
  missing: it may be a repo's name. Commands that only read, and projects that have their folder, work as before.

### Fixed

- `ccst pdata` and `ccst pm` no longer make a store or a folder for a name that only a repo has. They say that repos get records in a later release, and
  `ccst pm status` answers `not adopted`. `sync-check`, `dump` and `migrate-uuid` make no folder for such a store that an older version left; the summary of
  `sync-check --all-projects` then has the count `name-of-a-repo`, or `root-unreadable` when a root cannot be read.
- A store or folder can no longer be called `project:<name>`: `:` is refused in project names.
- `ccmsg` uses the folder's exact spelling, so a name typed in another case reaches its sessions.
- A projects root that cannot be read no longer ends `ccp`, `ccst doctor`, `ccst pm` and `ccst pdata` with a traceback. They name the folder, and
  `ccst doctor` warns (`pdata:projects-root`) that the projects in it were not checked.

## [6.23.1] - 2027-01-01

### Fixed

- `bash-hard-deny` also allows the verified removal of a merged branch as `git -C <absolute path> push <remote> --delete <branch>`, and runs the merged
  check in that directory. It used to allow only the plain command, alone or after `cd <absolute path> &&`. Any other git option is still refused.

## [6.23.0] - 2027-01-01

### Changed

- **The first `ccp PROJECT` in a project writes its orchestration prompt with you.** The session reviews how the project already works (its `CLAUDE.md`, recent
  sessions, mirror skills, scheduled jobs), proposes a prompt, writes `prompts/orchestration.md` when you agree, and goes straight on with the
  orchestration. `ccp` used to offer an empty default. This also applies to a project whose prompt is the untouched default.
- `ccp --dry-run` in a project without a prompt now succeeds and shows the first orchestration. It used to exit 1.
- `ccp status` shows an untouched default prompt as `default`, in JSON too. It used to say `present`.

### Added

- `ccp run` in a project without a prompt works by the default and leaves a proposal in `prompts/orchestration.draft.md`. Nothing follows it until you have
  reviewed it: `ccp`, `ccp run`, `ccp status` and the JSON field `notice` say that it waits. See "The first orchestration" in
  `docs/orchestration-command.md`.

## [6.22.0] - 2027-01-01

### Added

- **`ccp run PROJECT` works through a project's waiting messages without a person.** It returns at once with the session id, needs no terminal and has
  `--json`, so programs can start it. The session may write only in the project, has no network, sending tool, skill or MCP server, and does not load
  your settings, other than deny and ask rules, which all deny. What needs you stays open as a question. `CCST_RUN_MINUTES`, `CCST_RUN_BUDGET_USD`,
  `CCST_RUNS_PER_DAY` and `CCST_RUN_MODEL` set its limits. See "Unattended runs" in `docs/orchestration-command.md`.
- `ccp status PROJECT` shows what waits and how the last run went, and `--json` gives it to programs. `ccp stop PROJECT` ends a run.

### Changed

- `run` and `stop` are now commands of `ccp`. A project with that name is started with `ccp start run`.
- `ccst doctor` also checks the new store of runs, `ccp-runs.db`.

### Fixed

- `ccmsg list` and `ccmsg read` print subjects and names on one line, without control characters.

## [6.21.0] - 2027-01-01

### Added

- **A session processes messages from its own project when its turn ends.** A `ccmsg` message from another session of the same project folder, or of a
  folder inside it, no longer waits for you to type. Permission prompts, blocked actions and 8-digit codes apply as always. Messages from
  anywhere else are only announced. `CCST_PROJECT_MESSAGES=announce` turns processing off. See "Sessions talking to each other" in the README.

### Changed

- A session gets the messages of the project it was started in, also when it was started in a folder inside it (a worktree, for example) or when
  its shell has moved to another folder.
- A `claude -p` run no longer marks a project's messages read.
- With a prompt at most ten new messages are listed, and long subjects are cut. The rest come with the next prompt.

### Fixed

- Of two messages to a session or project sent in the same second, one could stay hidden until the next session start.
- A locked store could leave messages marked read that nobody was shown.
- A session that sent a message to its own project could be the one to receive it.
- Line breaks and control characters in a message's subject or in a read receipt no longer reach the digest.

## [6.20.0] - 2027-01-01

### Changed

- **A command the security review could not check, or gave no verdict on, is put to you.** It ran without a word before. `CCST_REVIEW_UNAVAILABLE=allow` restores
  that, and `block` refuses the command. **A run with nobody to ask (`claude -p`) treats the question as a refusal**: set `allow` for a scheduled
  run that must go on without the review.
- `ccst telemetry query --decision ask` lists those commands. An answer without a verdict is recorded as `unavailable`.
- `ccst doctor` shows what the security review does, as `bash-hard-deny:security-review`.

### Fixed

- `bash-hard-deny` no longer refuses a line that writes a heredoc and runs code because a file's name holds a delete word
  (`calendar-delete-list.sh`), because `xargs` feeds a program that only prints, or because a Markdown file it writes names a delete. A loop
  over the scripts of the current folder (`./$h`) is allowed when none of them deletes.
- The gate reads a path through a variable that the line sets at its start, so `$D/notes.md` no longer needs a code because the line mentions a
  settings file.
- **`D=~/.claude; echo {} > $D/settings.json` needs a code**, as do a link to that folder and `~/.CLAUDE`. The gate did not see them.
- The security review no longer runs into the hook's time limit when a database is locked.

## [6.19.0] - 2027-01-01

### Added

- **Approve 8-digit codes from your phone.** With an approval service on your machine, `ccst gate wait CODE` asks it and the gate accepts
  its signed answer. Off until `CCST_GATE_BROKER_URL`, `CCST_GATE_BROKER_TOKEN_FILE` and `CCST_GATE_BROKER_KEY` are set. CCST ships the gate's
  side; the service is separate. See `docs/approve-from-your-phone.md`.
- `CCST_GATE_TYPED_CODES=off`: only that service approves. This closes the gap that a prompt given on the command line of an ordinary
  session counts as typed.
- `ccst gate offer` prints the message that asks for approval before a call is tried. `ccst gate log --answers` lists the service's answers.
  `ccst doctor` shows `confirm-8digit:remote-approval`.

### Changed

- The gate's refusal holds the whole message to send the user, with a fresh code, instead of one line and instructions.
- **A code in a background session no longer approves.** The prompt given to `claude --bg` on a command line was recorded as typed by a
  person, so a session could approve its own calls.
- With the `gate-config` kind on, starting Claude Code with `--settings`, `--setting-sources`, `--bare` or `--safe-mode`, or with a gate
  variable set on the line, needs a code: the new session could otherwise run without the gate or with another key.
- A prompt sent through the SDK withdraws an offer, as a typed message does. It still never approves.

### Fixed

- A code typed after a `<twicc:context>` block is read.
- A call whose own text says "respond with" and a number can be approved.

## [6.18.0] - 2027-01-01

### Added

- **Correspondence is mirrored without asking.** In a project with a `correspondence/` folder and an installed mirror skill, a starting session
  mirrors what has arrived (hook `correspondence-mirror`, one session per project an hour), and so does `/pm-update-central-files`. Both then
  list every message with what it asks of you and by when. Turn it off with `CCST_CORRESPONDENCE_MIRROR=off`.
- **Mail labels for mirroring**: mirror skills also look for messages labelled `AI:Project:<project>:MirrorHere`, and mark archived ones
  `AI:Project:<project>:Mirrored`. A missing label is created; if that is not allowed, the report starts with what you have to do.
- `render_report.py` takes the status `audio-only` for a recording mirrored without a transcript or summary, and its table of mirrored recordings has
  a Status column. The `meetings-and-calls` reference lists the fields `mirror_state` and `audio_file`.

### Changed

- **`/pm-update-central-files` applies updates in the same run.** It compares what the session learned with the project's other records and files, then
  updates stale pdata rows and files on disk and reports each change with the old text, the new text and the source. Contradictions, ended or moved
  deadlines, new people, the project `CLAUDE.md`, renames, deletions and commits still wait for your approval.
- The workstream update that closes mirroring, orchestration and close-out runs writes its safe rows at once (next action, summary, new actions, dated
  deadlines) and asks about the rest.

## [6.17.0] - 2027-01-01

### Added

- **Optional `reply-format` section for `CLAUDE.md`**: Claude starts each reply with a numbered header and numbers every point, so that you
  can refer to a point by its number. Nothing adds it by itself. An upgrade asks in a terminal and prints one line elsewhere, and `ccst doctor`
  WARNs `claude-md:reply-format` until you add it (`ccst claude-md install --section reply-format --apply`) or decline it
  (`ccst doctor --mute claude-md:reply-format`).

### Changed

- The `messaging` section, the message list at session start and the `send-session-message` skill give the whole claim command,
  `ccmsg claim <id> --uuid <uuid> --session <name>`. The short form they gave does not run.

## [6.16.0] - 2027-01-01

### Changed

- **The copy that `>lss` keeps in a session's `working/` folder is named `lss-MESG<N>-<original name>`.** N is the number of the reply to that
  message, so you can see which message each screenshot belongs to. It needs replies that start with a `RESP<N>` header under a line of 70 `#`; in
  a session whose replies have none, the name stays `lss-<original name>`. A screenshot used in two messages is now kept twice.

## [6.15.1] - 2027-01-01

### Fixed

- `ccd` says so when a tag starts with the name of another project, or nearly does, and gives the tag to use if you do want that
  label here. It only said what the tag must start with.
- `ccd` no longer offers to correct a tag that starts with another project's exact name when that name is close to this project's.

## [6.15.0] - 2027-01-01

### Added

- `ccst doctor --mute CHECK` and `--unmute CHECK` take `--repo NAME|PATH` or `--project NAME`, to accept a problem in one repository or
  project and still hear about the others. `--list-mutes` shows these mutes as `--unmute` takes them.

### Changed

- **`ccst doctor` leaves out what you muted**, says how many problems that is, and does not count them in its exit code. Until now a mute
  acted only on `ccst doctor --drift`, so mutes you already have start to act here too. `--all` shows them as `[MUTED]`.
- Muting a check that gives one result per project or file (`pm:records`, `pdata-verify`, `pdata-fixed-limit` and others) by its bare name
  covers all of them. It had no effect.

## [6.14.1] - 2026-12-28

### Fixed

- `ccst doctor` WARNs (`git:commit-hooks`) when a repository of yours with a remote has no commit hook and you set no global `core.hooksPath`.
  It said OK although sessions could commit on `main` there. A repository you create WARNs until `ccst install-everything --apply` or the
  next upgrade.
- The same check lists missing hooks also when another hook lacks the check, and says how many repositories git could not read
  and how many folders without a commit hook `ccst` does not write to.

## [6.14.0] - 2026-12-28

### Changed

- **`ccst install-everything`, and so every upgrade, edits an existing `pre-commit` or `pre-merge-commit` hook in your global hooks folder**
  (the one your global `core.hooksPath` names): it adds the line that refuses a session's commit on `main` or `master`. Until now you had to
  add it. A copy of the hook is kept, and the upgrade says so in one line. `ccst gate uninstall-hooks --apply` takes the line out,
  `CCST_GIT_HOOKS=0` stops it. Hooks in repositories, push hooks, links and scripts in other languages are still only reported.
- If a dotfile manager deploys that hook, add the line to its source too, or it may remove the line or stop at the changed file.
- `ccst install-everything` creates the global hooks folder, with the commit hooks, when `core.hooksPath` names one that does not exist.

## [6.13.1] - 2026-12-28

### Fixed

- `ccst doctor` sees `CCST_CONFIRM_8DIGIT_GATED_TOOLS` when it is set only in the shell. It said that no tool needs a code, and that
  exceptions for those tools have no effect. What the gate blocks does not change.

## [6.13.0] - 2026-12-27

### Added

- `ccst doctor` check `git:commit-hooks`: WARNs when a commit hook of yours, which `ccst` never edits, does not keep sessions off
  protected branches.

### Changed

- `ccst install-everything`, and so every upgrade, adds the git hooks that refuse a session's commit on `main` or `master`. An upgrade
  says in one line how many it added. **If you already have a `pre-commit` hook, add the line `ccst gate install-hooks` prints**, in the
  place your hook is deployed from. `CCST_GIT_HOOKS=0` turns this off; `git config ccst.allowProtectedCommits true` allows such commits
  in one repository.
- The push hook is added by default only where the gate covers `publish`. `ccst gate install-hooks --apply` still adds all three.
- The commit hooks let a commit through when `ccst` is not installed. Every commit by a session was refused.
  Hooks written by 6.11.0 to 6.12.1 are updated, unless you have edited them.
- `ccst gate install-hooks` and `uninstall-hooks` handle your global hooks folder also when `CLAUDE_SESSION_TOOLS_REPO_ROOT` is not set.

## [6.12.1] - 2026-12-27

### Fixed

- The README covers what was added from 6.6.0 to 6.12.0 and several older commands and options it did not name. Setting up the git
  hooks is now an install step, which says that an existing `pre-commit` hook needs a line added, whatever tool deploys it.
- The changelog's comparison links cover every release.

## [6.12.0] - 2026-12-27

### Added

- `ccs --where` searches with an expression: `name:`, `path:`, `uuid:`, `content:`, `machine:` and `model:` terms, numbers such as
  `msgs:>10` or `tokens:>=100000`, `AND`, `OR`, `NOT` and parentheses.
- `ccs --records json|csv` prints one record per session with message, tool and exact token counts and the models used, read from the
  transcript. `--group-by FIELD` sums them.

### Fixed

- `ccs --days 0` lists today's sessions; it was ignored.
- A session is called empty (`ccs --emptiness`, the `delete-sessions` skill) only when none of its transcripts has a message you typed. For
  a forked session one transcript was read. Messages typed while Claude was working now count, and so does a line that cannot be understood.
- A damaged transcript line no longer stops `ccs --emptiness`.

## [6.11.0] - 2026-12-27

### Added

- `ccst gate pre-commit`, a git hook that refuses a Claude Code session's commit on a protected branch, also when a script makes it.
- `ccst gate install-hooks` adds it and the existing push hook to the folder your global `core.hooksPath` names and to the
  repositories directly under `CLAUDE_SESSION_TOOLS_REPO_ROOT`, without changing hooks that exist. `CCST_GIT_HOOKS=1` makes `ccst install-everything` do the same. Off by default.

## [6.10.1] - 2026-12-27

### Fixed

- The delete check no longer refuses a line that only lists and counts files with `find`, `stat` and `awk`.

## [6.10.0] - 2026-12-27

### Added

- `sessions.db` records the machine each session last ran on, and `ccst sessions list` shows it. Sessions recorded before this
  release show `unknown` until they run again.

## [6.9.0] - 2026-12-27

### Added

- `ccst doctor` check `pdata:projects-root`: a project whose `pdata` files are in both the projects folder and `~/cc`.

### Fixed

- `ccst pdata`, its sync hooks and jobs, and `ccst doctor` find projects under `CLAUDE_SESSION_TOOLS_PROJ_ROOT`, as `ccst pm` does.
  They looked only in `~/cc` unless `CCST_PROJECTS_ROOT` was set, which still wins. A project that exists only in `~/cc` stays there.
  Upgrade every machine that syncs a project.
- The `pm` hooks honour `CCST_PROJECTS_ROOT`.

## [6.8.0] - 2026-12-27

### Added

- `ccst doctor` check `confirm-8digit:gated-tools`: lists the tools that need an 8-digit code, and where the list was read
  from. It FAILs when the value in `settings.json` is not a string.

### Changed

- The managed `confirm-gate` section of `CLAUDE.md` gives two ways to act on something that needs sign-off: an 8-digit
  code, or a check that the action is safe and correct followed by doing it. It tells sessions not to stop and ask for a
  go-ahead otherwise, what to do when no code unlocks a call (a direct `terraform apply`), and which `ccst doctor --all`
  lines show what the hook blocks. What the hook blocks does not change.

## [6.7.1] - 2026-12-27

### Changed

- The managed `agents` section of `CLAUDE.md` also says when to use a subagent, when to run it in the background, and to
  keep at most 3 long-running agents in flight by default. The user or a project can set another number.

## [6.7.0] - 2026-12-27

### Added

- `ccst models status` and `ccst models check`: the models the `select-agent-model` skill was reviewed for, and whether
  the published list has newer ones. The bundled job `agent-model-review-weekly` runs the check; it makes one request a
  week to the public Claude documentation, and `CCST_NO_UPDATE_CHECK` turns it off.

### Changed

- `select-agent-model` gives a use for each of Haiku, Sonnet, Opus and Fable, leaves Fable to the user, and is loaded
  once per session instead of before every call. The managed `agents` section of `CLAUDE.md` says the same.

## [6.6.0] - 2026-12-26

### Added

- `>lss` in a `ccd`/`ccr` session also copies the screenshot to the session's `working/` folder as
  `lss-<original name>`, never overwriting a file. In a repository that does not git-ignore
  `cc-sessions/`, the copies are untracked files that `git add -A` stages: see the README.

### Fixed

- `>lss` reports a screenshot folder that cannot be read instead of failing.

## [6.5.0] - 2026-12-25

### Added

- `CCST_GATE_BRANCH_PUSHES=free`: pushes to protected branches and pull request merges need no code, while tags, releases,
  publications, and force pushes or deletions of a protected branch still do.

### Fixed

- A GitHub GraphQL `deleteRef` now needs a code.
- Shortened `git push` options (`--tag`, `--no-verif`) and every true spelling of `push.followTags` are recognised.

## [6.4.0] - 2026-12-25

### Added

- `CCST_REVIEW_BLOCK=1`: a `dangerous` review verdict blocks the command unless an 8-digit code approves it.

### Changed

- The security review is part of the `bash-hard-deny` hook and runs only on commands its rules allow.
  `bash-security-review` is no longer a hook; `ccst hooks install --apply` removes its entry and
  lengthens the merged hook's timeout.

## [6.3.0] - 2026-12-25

### Added

- An `overwrite` shell action kind: replacing or discarding content git cannot restore needs a code whose line names
  the files.

## [6.2.0] - 2026-12-25

### Added

- A `terraform` shell action kind: raw apply and destroy are refused, and changes to state need a code.
- `ccst tf review` and `ccst tf apply`: apply a saved plan only as reviewed, with a code whose line names what is
  destroyed or replaced; plans removing data-bearing resources are refused.

## [6.1.0] - 2026-12-25

### Added

- The 8-digit gate can require a code for shell commands, by kind of action: `publish`, `cloud-delete`, `sharing` and
  `gate-config` (`CCST_CONFIRM_8DIGIT_SHELL_ACTIONS`, off by default; `CCST_GATE_PROTECTED_BRANCHES`).
- `ccst gate pre-push`, a git pre-push backstop for pushes made by scripts.
- `ccst doctor` check `confirm-8digit:shell-actions`.

### Changed

- `ccst gate` commands no longer trigger the automatic install sync.

## [6.0.0] - 2026-12-25

### Changed

- **Breaking:** the 8-digit gate enforces by default. Set `CCST_ENFORCE_8DIGIT=warn` for the old warn-only behaviour.
- **Breaking:** a code approves only the actions whose approval lines are shown with it. The gate prints the line when it blocks a call.
- While a tool is gated and enforced, the gate's registration sets `onFailure: "block"`, so a gate that times out or cannot start
  stops the call. This needs Claude Code 2.1.295 or later. If `ccst` itself is broken, every tool call is then blocked: remove
  `onFailure` from the `confirm-8digit` entry in `~/.claude/settings.json` from a terminal.
- Telegram notices from the gate name the tool only.

### Added

- `ccst gate log` lists the approvals that have been used.
- `ccst gate verify`, and a daily job, check that each action on your required list is still blocked without a code.
- `ccst doctor` check `confirm-8digit:on-failure`.

### Fixed

- A code could be reused by subagents, could approve a different action from the one offered, and could be supplied by a prompt
  that did not come from the user.
- Malformed hook input no longer lets a gated call through.

## [5.17.2] - 2026-12-25

### Documentation

- Corrected the 5.17.1 entry: 5.10.0 to 5.17.0 were each published separately.

## [5.17.1] - 2026-12-24

The project records feature was built across versions 5.10.0 to 5.17.0, each published separately.
Use 5.17.1 or later, which the guide describes. To start using it, read
[the guide](docs/project-management.md). Upgrading changes nothing in a project until you run
`ccst pm adopt --write` there; the session-start list of due items is the exception, and appears for
any project that already has a `deadlines` or `workstream-status` group.

### Fixed

- `ccst pm adopt` and `ccst pm show` look for project folders under
  `CLAUDE_SESSION_TOOLS_PROJ_ROOT`, not only `~/cc`.

### Documentation

- A guide to workstreams, deadlines, actions, hand-offs and tags, with setup, daily use, checks and
  errors (`docs/project-management.md`).

## [5.17.0] - 2026-12-24

### Changed

- The managed `CLAUDE.md` task-tracking section says to use action and deadline records, not tasks, in
  a project that has adopted the record standard.

## [5.16.0] - 2026-12-24

### Added

- `ccst pm overview` shows open workstreams, next actions and due counts across projects.

## [5.15.0] - 2026-12-24

### Added

- `handoffs` records join the record standard and show in `ccst pm show`; the weekly orchestration
  skill keeps them and speaks of workstreams rather than threads.

## [5.14.0] - 2026-12-24

### Added

- `ccst pm link` tags records and files with a workstream; `ccst pm show <ws_id>` lists everything on
  one. Close-out and mirroring propose tags.

## [5.13.0] - 2026-12-24

### Added

- `actions` records are part of the record standard. In an adopted project the new
  `pm-task-redirect` hook refuses `TaskCreate` and gives the action-record command instead.

## [5.12.0] - 2026-12-24

### Added

- `ccst pm adopt`, `unadopt` and `status`. An adopted project's workstream and deadline writes are
  checked, likely duplicates are warned about, and `ccst doctor` lists records that break the standard.

## [5.11.0] - 2026-12-24

### Added

- `ccst pm due` lists overdue and due-soon deadlines and workstreams not checked recently.
- A session-start hook, `pm-due-digest`, shows the current project's due items.

## [5.10.0] - 2026-12-24

### Added

- A written standard for workstream and deadline records, including follow-ups, in the
  `pm-project-layout-reference` skill.

### Changed

- The close-out, mirroring and weekly orchestration skills update the workstreams and deadlines a
  session touched, and write only after approval.

## [5.9.1] - 2026-12-23

### Added

- The context warning and `claude-code-usage` know Fable 5.2, Mythos 5.2, Opus 5.6, Sonnet 5.6 and Haiku 5.5.
  Haiku 5.5 messages with a prompt over 100,000 tokens are priced at the higher rates.

### Changed

- Part of `bash-hard-deny` moved into two new modules; its behaviour is unchanged.
- A model id with no price of its own is now priced as the newest of these in its family.

### Fixed

- Sonnet 5.5 cache reads are priced at $0.10 per million tokens, the current published rate.

## [5.9.0] - 2026-12-23

### Added

- `bash-hard-deny` refuses `gh secret delete`, `gh variable delete` (and `remove`), `gh issue delete`, and
  `gh api graphql` mutations with a field whose name starts `delete`.
- It refuses `git push` with `--force`, `-f` or a `+` refspec. `--force-with-lease` alone stays allowed.
- It refuses `git worktree remove --force`, unless the worktree's absolute path is inside the session's
  scratchpad or `/tmp`, and `git stash clear`.

## [5.8.2] - 2026-12-23

### Fixed

- `bash-hard-deny` refuses a delete whose target holds `find`'s `{}` inside other text, such as
  `find <folder> -exec sh -c 'rm {}' \;`, which was allowed from a working directory under `/tmp`. The same applies to `mv` and to paths in
  inline Python.
- A script run after `cd <folder> &&` at the start of a command is now read from that folder.

## [5.8.1] - 2026-12-23

### Fixed

- Sending a message no longer fails when another message sent in the same second drew the same id.

## [5.8.0] - 2026-12-23

### Added

- `bash-hard-deny` reads `gh`, `curl` and `wget` commands word by word, so another spelling of a refused call is
  refused too: `gh api -X "DELETE"`, `gh -R a/b release delete`, `curl -sXDELETE`, `curl --request=PUT`,
  `wget --method=DELETE`, a method in a variable the line sets, and any of these inside `bash -c`, `xargs` or
  another program's arguments.
- It refuses more ways of sending data: `curl` with `--json`, `-F`, `-T`, `--data=x`, `-da=b` or `--data-ascii`, and
  `wget` with `--post-data` or `--post-file`. `http` and `xh` with DELETE, POST, PUT or PATCH are refused.
- It refuses `gh repo delete` and `gh release delete-asset`.
- It refuses more ways of removing a git ref: `git update-ref` with `-d`, `--stdin` or an all-zero value,
  `git send-pack origin :ref`, `xargs git branch` with no option of its own (`xargs git branch -d` stays allowed),
  and git commands that inline Python runs.

## [5.7.0] - 2026-12-23

### Added

- `bash-hard-deny` finds commands hidden in another command's arguments or input, and applies every rule to
  them:
  - behind more wrappers: `npm exec`, `nix shell -c`, `nix run --`, `tox exec --`, `setarch`, `linux64`,
    `prlimit`, `nsenter`, `systemd-inhibit`, `cgexec`, `rlwrap`, `lockf`, `envdir`, `toybox`, GNU `genv`,
    `gnohup`, `gstdbuf` and `gtime`, and `rimraf` run by name through `yarn` or `pnpm`;
  - after `fd -x` and `fd -X`;
  - in options that run a command: `tar --to-command`, `--checkpoint-action=exec=` and `-I`, `rsync -e`,
    `man -P`, `sort --compress-program`, `split --filter`, `less +!`, `zip -TT`, `rg --pre`;
  - in shell escapes of `sqlite3`, `psql`, `mysql`, `ed`, `vim`, `gdb`, `lldb` and GNU `sed`, in arguments,
    heredocs, here-strings and text from `echo` or `printf`.
- It refuses more tools that delete: `zip -m`, `7z -sdel`, `rclone move` and `rclone sync` (allowed with
  `--dry-run`), `rmtrash`, `safe-rm`, `trash-rm`, `trash-empty`, and AppleScript that tells Finder to delete.
- It refuses a move into a temp folder named through a variable (`D=/tmp; mv f $D`, `mv f "$TMPDIR"`), as it
  did when the folder was written out.
- It refuses a crontab given in the command that names a delete, a function that runs what is piped to it
  (`f() { sh; }; cat x | f`), and reads of the telemetry database by any command given its path.

## [5.6.0] - 2026-12-23

### Added

- `bash-hard-deny` looks for deletes in the script file a command runs however it is run: `./x.sh`,
  `source x.sh`, `/bin/bash x.sh`, `(bash x.sh)`, `bash -o pipefail x.sh`, `bash < x.sh`,
  `python3.12 x.py` and `uv run x.py`, as it did for `bash x.sh` and `python3 x.py`. The first line of a
  file run by its path decides which language it is read as. A file spelled from `~` is not read.
- In shell scripts it finds deletes anywhere, not only at the start of a line or after `;`, `&` or `|`:
  indented, after `then`, as `/bin/rm`, after `sudo`, with `find -delete` or `xargs`, and inside `$(...)`
  or `trap`. In these new places a delete whose every target is held in a variable is still missed.
- A shell script over 200,000 characters that names a delete is refused (`analysis-error`).

## [5.5.0] - 2026-12-23

### Added

- `bash-hard-deny` refuses more deletes written in a programming language:
  - Python: `Path(...).unlink()` and `.rmdir()`, `os.rmdir` and `os.removedirs` in inline code; and in
    inline code, heredocs and script files, any delete or shell-out under an imported or assigned name
    (`from os import remove`, `import shutil as s`, `from subprocess import run`) or passed on uncalled
    (`map(os.remove, paths)`);
  - Node: `rmSync`, `rm`, `unlink` and `rmdir` however `fs` is imported, in inline code, heredocs and
    script files; the Bun and Deno forms in `bun -e` and `deno eval`;
  - Ruby, Perl, R and Julia: `File.delete`, `FileUtils.rm_rf`, `remove_tree`, `file.remove` and similar in
    inline code.

  Inline deletes of a literal path in the scratchpad or `/tmp`, and of a temp file the code made
  itself, are allowed in the new Python spellings too; Node code has the literal-path allowance only.

### Fixed

- `bash-hard-deny` refuses a command (`analysis-error`) whenever its analysis passes 1.5 seconds, whatever
  the cause. A hook that times out lets the command run, and long code could make it do so. A script file
  over 10 MB, and Python over 200,000 characters (300,000 for all the Python in one command), or with very many f-string fields, that names a
  function a delete could use, are refused too. The hook now exits as soon as a refusal is printed and logged.

## [5.4.5] - 2026-12-23

### Fixed

- `bash-hard-deny` no longer refuses these harmless commands:
  - a script named inside `bash -c`, `eval`, `ssh`, `watch`, `trap` or `flock -c`, such as
    `bash -c './x.sh'` or `ssh host ./deploy.sh` (refused since 5.3.0). It is still refused when the
    line also copies, fetches or extracts files with a tool the hook knows, or runs `xargs` or
    `parallel`, or may write the script some other visible way. `su -c` is still refused, as `sudo`
    is. A script file run this way is checked for deletes, as `bash x.sh` is;
  - a plain `[ ... ]` in a line that mentions a delete, such as `[ -f x ] && grep -c rm x`. Forms
    that can run code held in a value (`-v`, arithmetic on a variable, `"$@"`, `"${a[$X]}"`) are
    still refused there;
  - an inline Python or Node delete of a literal scratchpad path that contains a word such as `popen`;
  - a scratchpad delete beside `git status`, `log`, `diff` or another plain inspection command;
  - `rm --help`, `trash --help` and `git clean --help`.
- The refusal for heredoc text that names a delete, beside other code, says what to do instead.
- README lists what `bash-hard-deny` does not stop, and corrects two errors: which `gh` calls are
  refused, and which delete spellings in Python and Node are missed.

### Changed

- CI runs the tests in parallel (`pytest-xdist`, in the `dev` extra), cancels a superseded
  pull-request run and limits how long a job may run.

## [5.4.4] - 2026-12-23

### Fixed

- A successful `ccsched run` now resumes a suspended job, and says so. Before, the job stayed
  suspended with a failure count of 0 and never ran again until `ccsched enable`.
- The scheduled-jobs skill no longer documents a `ccsched run --force` flag, which does not exist.

## [5.4.3] - 2026-12-23

### Added

- Python 3.14 is tested in CI and listed in the package classifiers.

## [5.4.2] - 2026-12-22

### Security

- The `move-session` cleanup script shell-quotes every path it mentions. Before, `$(...)` or
  backticks in a directory name ran when the script was run.
- The commands `move-session` prints for you to paste (cleanup, resume, re-run and `rm`) are
  shell-quoted for the same reason.
- The cleanup script is created owner-only (it was world-readable in `/tmp`).

### Fixed

- Two `move-session` runs for same-tagged sessions in the same second no longer overwrite each
  other's cleanup script; each script now has a unique name.

## [5.4.1] - 2026-12-22

### Fixed

- The context-window warning no longer measures against the wrong window when ccst's model table
  cannot know the real one: sessions with 1M context disabled (`CLAUDE_CODE_DISABLE_1M_CONTEXT=1`),
  `[1m]` model ids, a context cap, and model ids missing from the table (such as newly released
  models) now use the window Claude Code reports to the hook.
- Hook input that is valid JSON but not an object, or has a non-string `transcript_path`, no longer
  makes the context-window warning fail with a traceback; it exits silently. A non-string
  `session_id` falls back to the transcript's file name.
- The window label is exact for sizes that are not whole millions (`1500k`, not `1M`), and sizes
  just under or over a million read `1M`, not `1000k`.

### Changed

- The context-window warning takes the window from `context_window.context_window_size` in the Stop
  hook input (Claude Code v2.1.345 or later) when it is a plausible integer, and falls back to ccst's
  model table otherwise. Thresholds (150k and 200k tokens) are unchanged. For a model missing from
  the table, the message now attributes the window to Claude Code and says only the prices are
  defaults; the "window ASSUMED" wording remains for when no usable window is reported. When the
  transcript has no model id, the hook input's `model` names the model.

## [5.4.0] - 2026-12-22

### Added

- `ccp <project>` and `ccst orch <project>` start a project's weekly orchestration session: they
  change into the project, run `ccd` there with the tag `<project>-orchestration` (numbered when
  today's folder is taken) and a first message that points the session at `prompts/orchestration.md`
  and the `pm-do-project-weekly-orchestration` skill. With no project, or an unknown one, they show a
  numbered list to pick from; a unique prefix works as the argument. `ccp init <project>` writes the
  default prompt without ever overwriting an edited file (`--force` saves a `.bak` first and refuses
  when the project already keeps a profile in `orchestration-profile.md` or a `CLAUDE.md` line that
  names an existing file; it keeps the old file's permissions and reports unwritable folders as an
  error, not a traceback);
  `ccp status` shows each project's last orchestration session (a folder whose transcript Claude Code
  has deleted still counts; same-day numbered folders sort numerically) and prompt state; `--dry-run` runs
  every check of a real start. A real start needs a terminal. `ccst doctor` checks that `ccp` is on
  `PATH`. Guide: `docs/orchestration-command.md`.
- The orchestration skill ships `references/default-prompt.md`, the fill-in default that
  `ccp init` writes. Its Sources section reminds the session to run the mirror skill for every data
  source and communication channel at the start of each orchestration, before the report.

### Changed

- `pm-do-project-weekly-orchestration` reads `prompts/orchestration.md` first as the project's
  profile (when at least one field is filled in), treats a field still reading `<fill in>` as
  unanswered, and says a profile never overrides the skill's own rules. The older locations
  (`CLAUDE.md` line, `orchestration-profile.md`) still work.
- `ccd` and `ccp` share one rule for a session folder already in use (`sessions.session_name_taken`);
  `ccd.main` takes an optional clock for the date prefix.

### Fixed

- The orchestration skill no longer takes its own just-created session folder for the previous
  orchestration (a first run reported a gap of 0 days): it excludes the folder `CLD_SESSION_DIR`
  names.

## [5.3.0] - 2026-12-22

### Security

- `bash-hard-deny` refuses code that a command builds or feeds itself and that the hook cannot read
  (new rule `unreadable-code`), whatever the line mentions:
  - a shell or interpreter reading its program from a pipe, a process substitution, `coproc` or a
    duplicated descriptor, including `curl ... | sh` installers; a pipe from literal `echo`,
    `printf` or a `cat` heredoc into a shell or Python is read and checked instead;
  - a file that one command writes and another runs, sources, includes or loads in the same line
    (scripts, Makefiles, git config and hooks, `include.path`, `core.hooksPath`, `package.json`,
    Python modules, `LD_PRELOAD` and similar), unless every writer is literal `echo`, `printf` or a
    `cat` heredoc, whose exact text is then checked; `cp`, `mv`, `ln`, `tee`, `dd`, `curl -o`,
    archive extraction and any program naming the file count as writers, while `sed -i`,
    compilers, formatters and readable Python that edits a file in place make the line opaque;
  - a `bash -c` string, `eval`, `source`, `emulate -c`, heredoc or here-string fed to a shell,
    `awk` program, interpreter `-e` code, `ssh` remote command, `watch` or `trap` text holding a
    command substitution, a variable the line filled from one, `$_` or positional parameters;
  - `xargs` handing a shell its program, or `xargs -I` fed by anything but a file lister;
  - zsh glob qualifiers and expansion flags that run code (`*(e:...:)`, `*(+fn)`, `${(e)X}`,
    `${~X}`, `$~X`) and bash `${X@P}`;
  - changes to what a command name runs (`functions[...]`, `commands[...]`, `BASH_CMDS`,
    `hash -p`, `alias x=...`, `enable`, `zmodload`);
  - a decoder (`base64 -d`, `xxd -r`, `b64decode`, `fromhex`, ...) in an opaque line, or piped into
    anything but a data sink.
- `sudo`, `doas`, `su`, `pkexec`, `run0` and other privilege commands are found from parsed words
  in every command position (behind keywords and wrappers, inside `bash -c`, substitutions, `xargs`,
  `find -exec`, git aliases and `watch`/`ssh` text), not only at the start of a segment. Their
  refusal names the command (`privilege:<name>`).
- Deletes are found in more forms: `srm`, `rimraf`, `trash`, `wipe`, `gio trash`; `tar
  --remove-files`, `rsync --delete`, `git clean` without `-n`, `rclone purge`, `diskutil erase*`
  (unknown targets, `delete-option:<tool>`); git `-c` values, `git config` values, git options that
  run commands and variables such as `GIT_PAGER`, `EDITOR` or `PS4` are read as commands; inline
  `python -c` shell-outs and Node `child_process` calls to a delete are refused.
- About 55 wrappers are unwrapped (`uv run`, `uvx`, `poetry run`, `conda run`, `mise exec`, `npx`,
  `bundle exec`, `direnv exec`, `strace`, `arch`, zsh's `-` and `repeat`, ...); an unknown option is
  read both as a flag and as taking a value.
- The analysis stays linear in the length of the line, and one that passes a work budget or about
  2 seconds is refused with `analysis-error`, so a padded line cannot outlast the hook's 5 s
  timeout (which would let it run). `( ... )` subshells and `case ... esac` keep the pipe and
  redirections after them; zsh `--emulate`, fish `-C`/`--init-command`, `bash --rcfile` and
  `--init-file`, git `ext::` remotes, JXA `administratorPrivileges` and `launchctl bsexec` are
  read; a script written in the line inherits its runner's stdin; and the rendered text of
  `printf`/`echo`/heredoc writers is searched for deletes and `sudo`.
- Newly refused on purpose: `curl ... | sh` installers, `git clean -fdx`, `source <(...)`,
  `bash -c "... $(...)"`, a file copied, generated or extracted and then run in the same line
  (extract-then-build included), and bash extglob groups that contain `e` or `+`
  (except a leading `!(...)`, which is read as a subshell).
  Replaying a local history of 92,504 Bash commands refused 704 more (0.8%) and allowed none that
  were refused before. Code built inside an interpreter's own program, code read from disk or
  another host, and the other limits listed in the README are not defended against.

### Fixed

- `hooks.shell_parse` reads a backslash-newline where bash removes it (after `$`, inside operators
  such as `<\<newline><<`, in heredoc delimiters), reads a `(` glued to a word as part of it (zsh
  glob qualifiers, extglob) rather than as a subshell, and reads zsh's `$~X`, `$=X`, `$^X` and
  `=(...)` as expansions. A line could hide a command from the hook through each of these.
- The script-file check resolves a relative script against the session's directory, not the hook's.
- `bash-hard-deny` no longer refuses three kinds of command that delete nothing. Each kind is an
  exact shape that the hook reads in full, and in each one every word must be literal: no
  expansion, glob, brace, tilde or `$"`.
  - A read-only `awk` program in a line made only of read-only commands
    (`awk '{print $1}' notes.txt | grep -c unlink`).
  - `ssh` or `make` in a whitelisted form in a line of read-only commands, where only the runner's
    own words are searched for a delete (`make test && git log --oneline | grep -i "rm "`).
  - A command held in a variable assigned literally at the start of the line, checked as if
    written out, in a line that names no delete. On zsh such a loop runs nothing, because zsh does
    not split `$CMD`.

  Everything outside these shapes is refused as before, including the hostile variants found in
  review: brace words, `IFS` splitting, pipes into `{ }`, options after the `ssh` host,
  assignments in the line, line continuations and control characters, zsh glob qualifiers, `awk`
  output piped into a program, and `sudo` behind an unknown wrapper in a variable.

### Changed

- `hooks.shell_parse` records each word's position, the operator that ends each command and every
  redirection with its target, and now also each word's expansions, each command's heredoc bodies
  and whether it runs inside a process substitution.
- The `sudo` refusal line carries a trigger (`bash-hard-deny rule: sudo (privilege:sudo)`).

## [5.2.0] - 2026-12-21

### Added

- The skill `pm-do-project-weekly-orchestration`: a periodic project orchestration session. It
  catches up since the previous orchestration (found from its session folder and its handover note,
  never a fixed week), runs the project's mirror skills, checks pdata deadlines, calendar and `ccmsg`,
  presents a numbered decision list and this period's actions within a time budget, dispatches agents
  with one spin-off prompt per action that reports back by `ccmsg`, and writes a handover note. A
  per-project profile supplies the reading list, sources, rules and budgets.
- `tests/test_readme_skill_count.py`: the README's skill count and skill list must match the skills
  directory.
- `pm-project-mirror-reference/references/file-names.md`: the one shipped place that defines
  file-name patterns for correspondence, messaging apps, calls and meetings, the unknown-time token
  (`xxxx`), the attachment suffix (`-att-<n>`) and the precedence (project CLAUDE.md first).
  `pm-update-central-files`, `pm-create-project-mirror-skill`, the layout reference and the
  close-out reference point to it instead of copying the pattern.
- `pm-update-central-files` checks the pdata groups the session worked on and the project files the
  project CLAUDE.md names (checkpoint items, `session-output` excluded) and reports both; its
  correspondence audit ignores attachment files.
- Ordinary `ccst` commands print one stderr line, at most once a day, when a newer release is on
  PyPI, naming `uv tool upgrade claude-code-session-tools`. On by default, read from a cache so no
  command waits for the network, silent off a terminal, for hooks and for path installs.
  `CCST_NO_UPDATE_CHECK=1` turns it off. New `ccst update-check status [--refresh]`.
  New dependency: `packaging`.
- `ccst pdata get`, `schema list` and `schema show` take `--format table|json|csv`.
- Every `ccst pdata` command's `--help` ends with an `Output:` section.
- `ccst pdata list` and `query` take `--newest N`: the N most recently created matching records.
- `ccst pdata list`, `query` and `search` say on stderr when `--limit` leaves matching records
  out. Stdout and the exit code are unchanged.
- `ccst doctor` WARNs about instruction files and skills that hard-code a `ccst pdata` `--limit`
  that would drop the newest records as a group grows.
- `bash-hard-deny` logs every refusal to telemetry: the rule as the verdict, the command's
  sha256 hash, and trigger identifiers in a new `detail` field. No command text is stored. List
  refusals with `ccst telemetry query --hook bash-hard-deny --decision deny --detail`.
- `ccst telemetry query --detail` prints each row's detail; `ccst telemetry recover` also finds
  the commands behind `bash-hard-deny` hashes.

### Changed

- An unregistered `--field` on `ccst pdata add` or `update` now names the registered fields and
  the `schema show` command; `query --where` on an unknown field lists the valid ones.
- `ccst pdata list` and `query --format csv` print the header row when nothing matches (instead
  of a blank line) and no longer end with an extra blank line.
- `ccst pdata list` and `query` exit 2 on a `--limit` below 1, as `search` does. This fixes
  invalid input that was accepted: `0` returned nothing and a negative number meant no limit. Drop
  the flag to read everything. `--newest` below 1 exits 2 the same way. Rejecting input that never
  had a useful meaning is a fix, not a breaking change, so this is a minor release.
- Every `bash-hard-deny` refusal ends with a line naming its rule and trigger, for example
  `bash-hard-deny rule: delete-opaque (opaque-runner:ssh, mention:rm)`. What the hook blocks is
  unchanged.
- `telemetry.db` gains a `detail` column, added automatically the first time an existing store is
  opened. Adding a missing column now tolerates two processes doing it at once.

### Fixed

- A `bash-hard-deny` refusal no longer waits on the telemetry write. Its exit code used to come only
  after the insert, and a locked `telemetry.db` can make SQLite wait as long as the hook's own
  timeout; Claude Code treats a timed-out hook as non-blocking, so the refused command could have
  run. The refusal is now printed first and the write runs in a thread given at most one second;
  a slow or failed write loses only its row.
- The pdata migration guidance told users to install `cc-session-tools==3.16.2`, a release that no
  longer exists on PyPI (an unpinned `cc-session-tools` installs an empty stub). The runbook, the
  `ccst pdata migrate-uuid` messages and the format 3 message now install it from its git tag after
  uninstalling the current tool, export `CCST_NO_AUTO_SYNC=1` while the old tool is installed so it
  cannot rewrite `~/.claude`, and finish with `ccst doctor`. The runbook gains one "Swapping to the
  3.x tool" section (sessions closed, every scheduled `ccst` job disabled and re-enabled afterwards,
  the tag's commit id checked) and recovery rows for a failed tag install and for `ccst doctor`
  failing `install:synced` afterwards.

## [5.1.1] - 2026-12-21

### Changed

- Every shipped skill now names only skills shipped in this package. `pm-project-mirror-reference` and
  `pm-create-project-mirror-skill` no longer list particular mirror skills: the reference points to
  `pm-create-project-mirror-skill` for creating one, and the creating skill talks about the kinds of
  source it can mirror (email, case portals, messaging apps, online forums, call and meeting
  recordings, shared drives, ticket trackers). `pm-update-central-files` refers to the project's own
  correspondence mirror skill, and falls back to archiving by hand. `pm-pdata-do-audit-and-prepare-to-migrate`
  describes sync-conflict cleanup in its own words instead of invoking an outside skill, and
  `analyse-cc-usage` and `do-executor-critic-assessor-loop` no longer name outside skills.

### Added

- `tests/test_shipped_skill_references.py` fails when a shipped skill names a skill that this package
  does not ship.

## [5.1.0] - 2026-12-20

### Added

- The skill `pm-project-mirror-reference`: the shared reference for the project mirror skills (the
  key-parties and selectors groups, the project profile, the close-out procedure and a report
  renderer). It moves here from the personal config repository, which removes its copy.
- The skill `pm-create-project-mirror-skill`: a nine-phase procedure for creating a skill that mirrors
  records from an external system (email, a messaging app, recordings, a portal) into a project, with
  a reuse check, a test procedure and drift checks for sources that change over time.

## [5.0.0] - 2026-12-20

### Removed

- **Breaking**: the `confirm-8digit` hook no longer ships built-in exceptions. The marker-based
  exemptions for specific tools and the self-send exemption for one mail tool are gone from the
  code. A deployment that relied on them must set `CCST_CONFIRM_8DIGIT_EXCEPTIONS` before
  upgrading; until it does, those calls need a code like any other gated call (warn or block,
  per `CCST_ENFORCE_8DIGIT`).

### Changed

- **Breaking**: the PyPI package is now `claude-code-session-tools` (it was `cc-session-tools`);
  only releases from 5.0.0 exist under the new name. The commands (`ccd`, `ccr`, `ccs`, `ccst`,
  `ccmsg`, `ccsched`) and the import package `cc_session_tools` are unchanged. Both names ship the same
  commands, so the old tool must go first: `uv tool uninstall cc-session-tools`, then
  `uv tool install claude-code-session-tools`, then `ccst install-everything --apply` (the sync
  repoints the skill links, which sit inside the tool folder). `install-everything.sh` stops with
  these steps when it finds the old package.
- `pm-update-central-files` now points to the correspondence skill by its new name,
  `mirror-project-correspondence-records` (the skill itself ships outside this package).

### Added

- A warning when git's effective `core.hooksPath` names a folder that does not exist, is not a
  folder or is empty, so git silently runs no hooks: from the new `hooks-path-warning` hook at
  session start and before Claude runs `git commit` or `git push` (it never blocks), and from
  `ccst doctor` (`git:hooks-path`). If 5.0.0 is already installed, add the hook with
  `ccst hooks install --apply`.
- `CCST_CONFIRM_8DIGIT_EXCEPTIONS`: a JSON array of rules, each naming a `tool` and a `marker`
  and/or `self_send` condition, optionally narrowed by `field_equals_env` and `field_prefix`.
  An invalid value, including a key set to `null` or a value nested too deeply to parse,
  applies no exceptions and says why on stderr. See the README's "Confirmation gate
  exceptions", which also explains why a marker is not user consent.
- `ccst doctor` reports the configured exceptions (`confirm-8digit:exceptions`), FAILs when the
  value is invalid, and WARNs when a rule names a tool that is not gated.
- `scripts/check_pii.py` fails on personal details in the repository; the test suite and the release
  workflow run it. Approved placeholders pass; private terms live in a file outside the repository.
  A `CCST_PII_TERMS_FILE` that is set but is not a readable file, or a path argument that is not a
  file, exits 2. Symbolic links are checked by their target path, not followed.
- Git hooks that keep personal details out of what is committed and pushed:
  `python3 scripts/pii_hooks.py install` (also `uninstall` and `status`). pre-commit and
  pre-merge-commit check staged added lines and file names, commit-msg the message, pre-push every
  new commit (content, message, author and committer), ref name, annotated tag and any blob or
  tree a tag points at, so commits made with hooks skipped are caught before publication. Content
  is checked whatever the gitattributes say. The shims live in `~/.config/ccst/git-hooks`, so the
  clone can be moved. Every hook first runs the machine's own hook of the same name (global or
  system `core.hooksPath`, include files followed, else `.git/hooks`) with the same arguments and
  input; every hook git looks up by name is chained this way except `push-to-checkout` and
  `proc-receive`. Setting `ccst.piiRequireTerms` makes the private term list mandatory; the
  installer sets it when a list exists. See `docs/personal-details-guard.md`.
- `scripts/check_pii.py --hook pre-commit|pre-merge-commit|commit-msg|pre-push`, the checks those
  hooks run.

### Changed

- With `CCST_ENFORCE_8DIGIT=block`, any unexpected error inside the `confirm-8digit` hook blocks
  the call (exit 2). Before, a crash exited 1, which Claude Code treats as non-blocking.
- A `self_send` rule exempts only Gmail-shaped input: any key outside a fixed list, or a
  recipient that is not a single plain string, means no exemption.
- Personal details throughout the repository are replaced with placeholders.
- `.claude/CLAUDE.md` sets out complete rules for personal information: what counts, the
  placeholders to use, where the rules apply, the hooks, and what to do after a leak.
- Tests use invented tool, service and project names throughout.
- `reduce-persistent-context` no longer ships a hardcoded list of duplicate skill-name pairs, which
  were specific to one setup. It now finds duplicate skills by description similarity only, so two
  skills with similar names but different descriptions are no longer reported.

## [4.18.6] - 2026-12-12

### Changed

- The `pm-update-central-files` skill names the correspondence skill `pm-do-project-correspondence-mirror`. It was renamed from `archive-correspondence`, so the old name no longer resolved.

## [4.18.5] - 2026-12-12

### Fixed

- `bash-hard-deny` rule 14 also allows the verified removal of a merged branch when it follows one `cd <absolute path> &&`, and runs the merged check in that directory. Any other prefix is still blocked.

## [4.18.4] - 2026-12-12

### Fixed

- `ccst pdata schema list` shows a record group that has fields but no records, with `rows=0`. It was left out, so callers concluded the group did not exist.
- `ccst pdata rename-group --write` backs up only what it changes, the project database and the manifest, not the whole project folder. A rename in a large project took minutes.

## [4.18.3] - 2026-12-12

### Fixed

- `bash-hard-deny` rule 13 (local branch force delete) reads the commands the shell would run, as rule 14 does, so bundled and abbreviated options, subshells, later lines, `bash -c` and wrappers are found. Text that only mentions a force delete is no longer blocked in a command the hook can read.
- Rules 13 and 14 also read a command given to git as the value of `--upload-pack`, `--receive-pack`, `--exec`, `--to-cmd`, `--cc-cmd`, `clone -u` or a `config` shell alias.

## [4.18.2] - 2026-12-12

### Fixed

- `bash-hard-deny` rule 14 missed many spellings of a remote branch deletion and auto-approved them, including for the default branch: `-qd`, `--del`, `+:<branch>`, `--mirror`, `--prune`, a quoted flag, `/usr/bin/git`, `git -C`, a subshell, `bash -c`, a push after `&` or on a later line. It now reads the commands the shell would run. A commit message or other quoted text that only mentions a deletion is no longer blocked, unless the same command also runs code the hook cannot read. Every push that reads arguments from `xargs` is now blocked.

## [4.18.1] - 2026-12-12

### Fixed

- `bash-hard-deny` read a `case` pattern as a command, so a loop such as `case "$s" in completed*) true;; *) false;; esac` was blocked as a delete: `*` could name any command. The parser now treats patterns as data and still checks the commands in each list and any substitution in the word or a pattern.

## [4.18.0] - 2026-12-12

### Changed

- `bash-hard-deny` rule 14 now allows `git push <remote> --delete <branch>` (or `-d`), run on its own, for the branch of a merged pull request. The hook checks this on GitHub with `gh`: the branch tip must be the head of a PR from the same repository merged into the default branch, the branch must not be the default branch, no open PR may use it as head or base, and the repository must not be a fork. Every other deletion the rule detects, and any failure or timeout of the check, stays blocked (the README lists spellings it does not detect). This lets a merge workflow remove its merged branches without a hand-run command.

## [4.17.2] - 2026-12-10

### Added

- `tests/test_typecheck.py` runs the CI type check (`mypy src`) inside `uv run pytest`, so a type error that CI would reject now fails the local test run too.

## [4.17.1] - 2026-12-10

### Fixed

- `encode_cwd` (and the delete-sessions project-key encoder) replaced only `/` and `.`, but Claude Code replaces every character that is not an ASCII letter or digit. For a project path containing `_`, a space or other punctuation the tools looked for transcripts, task lists and project keys under the wrong `~/.claude/projects` directory (so `ccst sessions backfill`, `ccr`, move-session and delete-sessions missed them). They now use Claude Code's encoding. Paths of only letters, digits, `/`, `.` and `-` encode exactly as before; nothing on disk moves, because Claude Code already wrote under the correct key.

## [4.17.0] - 2026-12-10

### Added

- `ccst sessions backfill [--execute] [--since YYYYMMDD] [--before YYYYMMDD]` imports session folders that have no `sessions.db` row, so sessions that predate the database (or were synced from another machine) become visible to `ccs` and `ccl --global`. Rows are keyed by the uuid of each transcript whose `custom-title` names the folder (a forked session gets one row per transcript), with `last_active` taken from the transcript's modification time. Existing rows are never changed; a folder with no matching transcript is reported. Dry-run by default.

## [4.16.0] - 2026-12-10

### Changed

- Project directories under the strict root (`CLAUDE_SESSION_TOOLS_PROJ_ROOT`) may now contain single dashes between lowercase letters and digits (`photo-archive`). The rule is `^[a-z0-9]+(-[a-z0-9]+)*$`: underscores, uppercase, and a leading, trailing or doubled dash are still rejected, so `photo-archive` and `photo_archive` can never share the key Claude Code encodes for them in `~/.claude/projects`. The tag rule is unchanged (`<project>-<label>`); a tag is split by the known project name, never by its first dash.
- `ccd`'s typo and missing-prefix prompts compare as many leading tag terms as the project name has, so a correct tag for a dashed project no longer triggers a prompt.

## [4.15.0] - 2026-12-10

### Added

- `ccst gc sweep-session-env [--older-than-days N] [--session-env-dir PATH] [--execute]` removes the empty `~/.claude/session-env/<uuid>/` directories Claude Code leaves for every session. `ccst gc prune` only handles directories of sessions with no transcript, so the ones belonging to live sessions piled up (tens of thousands). Dry run by default; a directory with any content is never removed (`os.rmdir` refuses it, even if a file appears after the listing).

## [4.14.0] - 2026-12-10

### Changed

- `bash-hard-deny` allows deletes whose every target is strictly inside `/tmp` (any depth), as it already did for the session scratchpad. `/tmp` itself, `..`/symlink escapes and a session's `working/` and `out/` stay blocked.
- The deletion block message now says the hook constrains what the agent runs, that product code can still be written with Edit or Write, and asks for a deletion list with a paste-ready command.

### Fixed

- A heredoc on a line such as `ccmsg send --subject "fix python"` was treated as fed to an interpreter. A line that starts with a data command (`ccmsg`, `cat`, `tee`, `gh`, `git`, `echo`, `printf`, `ccst`) and chains nothing else no longer counts; any other line with an interpreter word anywhere is scanned as before.
- Deleting Claude Code's per-uid temp root (`/tmp/claude-<uid>`) or anything above it, for example `rm -rf /tmp/*`, is blocked; it would remove every session's scratchpad.
- `os.rmdir`, `os.removedirs` and `Path.rmdir()` in a script file or heredoc are now blocked like the other delete calls; shell-outs to a delete verb are recognised as `/bin/rm`, in argv lists and in keyword arguments.
- A Python script file or heredoc that only named a delete (docstring, string, message) was blocked. `python*` code is now parsed and only calls count, including shell-outs such as `subprocess.run(["rm", ...])`, which the text scan missed. Unparseable code and code using `exec`/`eval`/`getattr` is still scanned as text.

## [4.13.0] - 2026-12-10

### Changed

- `ccl` now defaults to `--order-by active` and `--limit 10` whether or not `--global` is given, and prints a stderr line for each default it applies (`ccl: --order-by not given, defaulting to --order-by active`). Pass `--order-by` (or `--sort`) and/or `-n`/`--limit` to override. The defaults apply to listings only: `ccl <query>` still searches everything. `ccl` sets `CCS_CCL_DEFAULTS=1` for `ccs`, which applies them; `ccl-global` and `ccl-recent` apply none. The installed function refreshes on the next `ccst` command.

### Fixed

- `ccs --limit` / `ccl -n` now works in list mode with every `--order-by` value (`start`, `update`, `opened`, `active`). It was rejected for `start` and `update`, although `ccl --help` implied otherwise. In a search (a query given) `--limit` still requires `--order-by opened` or `active`; the help, epilog and README now say so.
- `ccs --order-by updated` is accepted as an alias for `update`.

## [4.12.1] - 2026-11-27

### Changed

- The context-window warning now says when the prompt cache expires and what a turn costs with a cold cache: `CONTEXT (15:13, cached till 16:13) ... (Sonnet 5.5, ~$0.10/turn cache reads, ~$2.00/turn uncached)`. The expiry is the last response's time plus the cache lifetime recorded in the transcript (1 hour or 5 minutes). "Uncached" is the whole context written back to the cache at the model's cache-write price for that lifetime. The unknown-model message states the default cache-write price it assumed.

## [4.12.0] - 2026-11-26

### Added

- The `review-session-and-improve-claude-setup` skill is bundled: the interactive half of the self-improvement loop. Mode A notes friction as one Inbox line, Mode B reviews one session, Mode C (`/review-session-and-improve-claude-setup periodic`) reviews the accumulated signals; every change still waits for your approval at a checkpoint table. It reads the loop state with `ccst self-improvement status` and calls no shell scripts.
- `ccst self-improvement record-review --mode B|C --findings N --applied N --deferred N` appends one interactive review line to `reviews.log` in the state directory CCST uses (it follows `CCST_DATA_HOME`). The skill runs it at the end of every review.

### Changed

- The nudge, the FAIL message and `ccst self-improvement status` always name `/review-session-and-improve-claude-setup periodic`; the fallback to `ccst self-improvement status` when no such skill was installed is gone.

### Upgrade note

- If `~/.claude/skills/review-session-and-improve-claude-setup` is a real directory (a copy another tool installed), the install sync will not replace it: `ccst install-everything --apply` exits 1 and `ccst doctor` reports `skill:review-session-and-improve-claude-setup` FAIL. Delete that directory, then run `ccst install-everything --apply`. `ccst skills install --apply --force` moves it to a `.bak-<timestamp>` directory instead; delete that backup too, since Claude Code would still load its `SKILL.md`.

## [4.11.0] - 2026-11-26

### Added

- Two weekly ccsched jobs are bundled and enabled by default: `self-improvement-signals` (`ccst self-improvement collect-signals`, counts only, no model call) and `self-improvement-auto-review` (`ccst self-improvement auto-review`). Once the loop is set up, the review uses your Claude Code subscription usage: at most one paying run per 7 days, capped at USD 0.50. Both commands call only CCST.
- `ccst self-improvement init` sets up the loop by creating `~/.claude/self-improvement-backlog.md` with empty `## Inbox` and `## Entries` sections. It never overwrites or follows an existing file or symlink, and exits 1 when an existing backlog has no `## Inbox` line.
- `ccst ccsched-jobs install` and `ccst doctor` report a registration of either job id that runs another tool's `collect-signals.sh` or `run-headless-review.sh` script, with the migration steps (`ccsched remove <id>`, then `ccst ccsched-jobs install --apply`), and never replace it. Such a registration is not recorded as installed by CCST, so removing it lets the next install register the bundled job.
- `ccst doctor` check `self-improvement:loop`: WARN when a self-improvement job is enabled but the loop is not set up.

### Changed

- The self-improvement loop stays quiet until it is set up (the backlog exists with a `## Inbox` line). Before that, `auto-review` logs `skipped` with cost 0 and sends nothing instead of logging `failed` and notifying every week, `collect-signals` sends no FAIL message and ends its line with `loop not set up (run ccst self-improvement init)`, and the nudge is silent even when the state directory exists. `status` says whether the loop is set up.
- The nudge and the FAIL message name `/review-session-and-improve-claude-setup periodic` only when that skill is installed, and `ccst self-improvement status` otherwise.

### Security

- `auto-review` also removes `ANTHROPIC_BASE_URL`, `ANTHROPIC_UNIX_SOCKET`, `ANTHROPIC_CUSTOM_HEADERS`, the provider base URLs and the gateway and other third-party provider credentials and switches the `claude` CLI honours, so a gateway cannot receive the digest. `ccdapi`/`ccrapi` are unchanged.

## [4.10.0] - 2026-11-26

### Added

- `ccst self-improvement` runs the configuration self-improvement loop without any other repository installed. `collect-signals` writes a counts-only snapshot (backlog Inbox lines and age, open entries, `ccmsg` messages unclaimed for more than 14 days, hook denies in 7 days, the drift push count and "Open - none fixed" reliability rows) to `~/.local/share/claude/self-improvement/signals.env`, computes loop health and auto-review health, prints one summary line and sends at most one Telegram message per 7 days on a FAIL (`--no-escalate` turns it off). It makes no model call, and never creates a missing `ccmsg` or telemetry store. `auto-review` runs one headless, proposal-only `claude -p` review (sonnet, no tools, `--max-budget-usd 0.50`) at most once per 7 days over a digest of at most 120 KB, and appends validated proposal lines to the backlog Inbox; it never edits configuration. It uses the Claude Code subscription login only: API-key and Bedrock/Vertex/Foundry variables are removed from its environment, and a missing subscription login, a missing `claude`, a missing backlog Inbox or no time left is logged as failed with cost 0 and notified, without calling the model. `nudge` previews the session-start nudge without recording it, and `status` prints the snapshot, the last reviews and the headless cost since the last interactive review. File names and formats match the bash implementation, so existing state carries over.
- `self-improvement-nudge` SessionStart hook, in the default hook bundle: shows one line, at most once a day, when a periodic review is due once the loop is in use (its state directory or `~/.claude/self-improvement-backlog.md` exists; an install that never used it is never nudged) (no interactive review in 30 days, a signal total of 10 or more, or a review 14 or more days old with a non-zero signal). It stays silent when a `self-improvement-nudge.sh` SessionStart hook is also registered, so the two never both show.

## [4.9.0] - 2026-11-26

### Added

- `ccst pdata search` finds records by text without dumping whole groups. It searches one or more record groups of a project in one call (`--group`, repeatable, with each row naming its group) by substring (`--text`) or Python regex (`--regex`), case-insensitive unless `--case-sensitive`, inverted by `--not-text`, over `content`, `file_path` and every TEXT extension field or only the `--fields` named. Repeatable `--where` clauses use exactly the `pdata query` syntax and quote handling, and `--since`/`--until` take yyyy-MM-dd dates on a `--date-field` (TEXT fields holding ISO dates, or epoch fields compared by local day). Output is JSON (default) or CSV, with `--select` (always keeping `id` and `record_group`), `--snippet N` context around the first match, `--sort FIELD` with `--desc`, `--limit` and `--count-only`. No match exits 0 with `[]`, a CSV header or `0`; contradictory or empty requests, unknown groups or fields (listing the valid ones), bad regexes and non-ISO dates exit 2 before any record is read. The search never writes to or creates a store and never returns soft-deleted records.
- The `pm-pdata-do-update-consuming-skills`, `pm-pdata-do-update-project-docs` and `pm-pdata-design-schema` skills point sessions at `ccst pdata search` for finding records by text.

### Changed

- `ccst pdata list --format csv` and `ccst pdata query --format csv` end lines with LF instead of CRLF, matching the repo's CSV convention.

## [4.8.0] - 2026-11-25

### Added

- `bash-hard-deny` allows deletes inside the calling session's own Claude Code scratchpad (`<CLAUDE_CODE_TMPDIR or /tmp>/claude-<uid>/<encoded project dir>/<session id>/scratchpad`, pinned from the hook payload's `session_id` and `transcript_path`): `rm`, `rmdir`, `unlink`, `shred`, `find -delete`/`-exec rm` and inline `python`/`node` deletes pass when every target is a literal path strictly inside it. The scratchpad itself, other sessions' scratchpads, a session's `working/` and `out/` folders and everything else stay blocked, as do targets that use variables, substitutions, `~`, brace expansion, globs at or above the scratchpad, or `..`/symlinks leading out of it, and any command that also runs `ln`, `mv`, `cp`, `git` or similar. Every deletion block message now names the scratchpad path next to the deletion-list guidance.

### Changed

- `bash-hard-deny` parses the command and matches delete verbs only in real command positions, so a `grep` pattern, an `echo`/`printf` body, a commit message, a comment or a data heredoc that mentions `rm` is no longer blocked.
- `bash-hard-deny` now also blocks deletes it previously missed: inside `bash -c`/`sh -c`/`eval` strings and `<<<` here-strings, a pipe into a bare `sh`/`bash` whose text mentions a delete verb, `xargs rm`, `find -delete`, `find -exec rm`, `RM` and `rm${IFS}x`, the `g`-prefixed coreutils names (`grm` etc.), and a direct `mv` nested in a shell string. `/private/tmp`, `/private/var/tmp` and Claude Code's per-uid temp root count as delete-by-move destinations, so a file cannot be moved into the scratchpad and deleted there. A command that runs code the hook cannot read - a variable or glob as the command, a dynamic `-c`/`eval` argument, a shell reading stdin, `source`, `trap`, `ssh`, `su`, `watch`, `awk`, `perl`, `make`, arithmetic, a function definition, a heredoc-written script that the same command runs, or text the parser cannot read - gets no scratchpad allowance and is blocked whenever it mentions a delete. Any error while analysing a command now blocks it instead of letting it run unchecked.

## [4.7.0] - 2026-11-25

### Added

- `ccmsg send --to-project` accepts an absolute or `~`-prefixed folder path as well as a project name. The path, or any folder inside it such as `cc-sessions/<tag>`, resolves to the project a session started in that folder belongs to, using the same rule as the sender side, and the message is stored for that project. A path inside no project under a configured session root, a path that cannot be expanded, or a relative path (including `.` and `..`) exits 2 with an error naming it and stores nothing. Unset or misconfigured session roots exit 2 with the `[CST-ROOTS-CONFIG-ERROR]` message rather than a misleading "matches no known project". A message sent to a path reaches sessions started in the containing project folder, not a session started in a subfolder such as a worktree.
- `ccmsg --help` and `ccmsg list --help` define the message statuses `sent`, `read`, `claimed` and `archived`: what moves a message into each, the session-start relisting of read messages, first-claim-wins, the 14-day auto-archive of claimed messages (unclaimed ones are never auto-archived) and what `ccmsg unarchive` restores. `ccmsg read` does not change a message's status.
- `ccmsg send --help` and the `send-session-message` skill recommend `--body-file`, written under the session's `working/` folder, for long or code-like bodies, because PreToolUse Bash hooks match the full command text and can block a send whose inline body only mentions a blocked command.
- The `manage-recurring-cc-jobs-using-ccsched` skill notes that `ccsched` has no one-shot form and points single future-dated reminders to `/schedule`.

## [4.6.0] - 2026-11-25

### Added

- `ccst move-session` derives a compliant tag when a MOVE into a strict-root project fails only because the tag suffix lacks the `<project>-` prefix: one leading `<src-project>-` is stripped and `<dst-project>-` is prefixed, and the move continues as MOVE+RENAME. A `NOTE: tag changed from <old> to <new> ...` line appears in the plan, the execute output and the DONE block. An explicit `--rename-tag` is never overridden, other validation failures are not masked, and a suffix that has the `<project>-` prefix but no label fails with the label error rather than triggering a derivation.
- `ccst move-session --no-auto-rename` restores the hard validation failure for that case.

### Fixed

- `ccst move-session` verification no longer fails a session that changed directory into a path the move rewrites, such as its own `~/.claude/projects/<src-key>/` directory: every destination `cwd` is accepted if it is the destination cwd, a source `cwd` the rewrite left unchanged, or the rewritten form of one of the session's own source `cwd` values (the source cwd or a path under it, or its transcript directory or a path under it). Any other value, including a sibling such as `<src-cwd>-archive` that the plain string rewrite mangled, is printed as `cwd_unexpected`.
- A failed verification during `--execute` now removes what that run created (destination session directory, destination transcript and any parent directory it made that is empty again), lists each removed path and leaves the source untouched, so the same command can be re-run. Verification now runs before the memory copy. An exception during the copy or rewrite step (an unreadable file, a full disk, an interrupt) rolls back the same way and prints `COPY: FAIL` instead of leaving a half-copied destination.
- The move-session skill and `--dst-cwd` help now name the `CLAUDE_SESSION_TOOLS_REPO_ROOT` / `CLAUDE_SESSION_TOOLS_PROJ_ROOT` environment variables as the session roots, instead of the retired `~/.claude/cc-session-roots.txt` file.

## [4.5.0] - 2026-11-21

### Changed

- `ccmsg claim` now also accepts a message that a session has already auto-read, so session-, project- and description-addressed messages share one lifecycle: `sent`, `read`, `claimed` (dealt with), `archived`. A project message claimed by one session stops listing for every session of the project, and the original reader stays recorded so the sender's receipt is unchanged.
- The session-start "Read but not yet handled" section now tells the session to run `ccmsg claim <id> --uuid <uuid> --session <label>` once a message is dealt with, with the session's own values filled in. `ccmsg archive` remains available to discard a message without handling it.
- The bundled `CLAUDE.md` messaging block and the `send-session-message` skill say that every kind of message is claimed once handled.

## [4.4.0] - 2026-11-21

### Added

- `ccmsg unarchive <id> [<id> ...]` restores archived messages that were never claimed (to `read` if they had been read, otherwise `sent`) so they are listed again at session start. Claimed, non-archived and unknown ids are reported as failures and make the command exit non-zero.

## [4.3.0] - 2026-11-21

### Changed

- `ccmsg` automatic retention now archives only messages that were claimed more than 14 days ago. A message nobody claimed (still `sent`, or auto-read by a session) is never archived automatically at any age; use `ccmsg archive` to clear one.

### Added

- The session-start delivery digest re-lists every still-unclaimed description-addressed message with its age, even if an earlier digest already showed it, capped at 5 lines with a "+N more, see `ccmsg list`" tail.
- The session-start digest also lists auto-read session- and project-addressed messages that nobody has archived, with age, in a "Read but not yet handled" section until they are archived with `ccmsg archive`.

## [4.2.1] - 2026-11-21

### Fixed

- `ccst pdata query --where` no longer compares a quoted value with its quotes attached, so `--where "corr_key = 'mail:abc'"` and `LIKE 'x%'` on extension fields match the records they should instead of returning no rows.

## [4.2.0] - 2026-11-21

### Added

- `ccd` prints a one-line note to stderr before launching when a configured session root is not covered by
  `permissions.additionalDirectories` in `~/.claude/settings.json`, naming the root and the fix. Sessions on such a
  machine ask permission for each cross-project access, and nothing at launch said why. The launch itself is
  unchanged, and nothing is printed when every root is covered, when `settings.json` is missing or unreadable,
  on `--dry-run`, or when validation fails.

### Changed

- The rule for whether a session root is covered by `additionalDirectories` now lives in one place
  (`lib/roots.covering_entry`), shared by `ccd` and the `ccst doctor` check, so the two cannot drift.

## [4.1.3] - 2026-11-20

### Fixed

- **`ccd` no longer stops on a trust prompt for every project under the session roots.** Claude Code 2.1.326
  and later asks "Adding a new directory" for each `--add-dir` folder that is not yet trusted and never saves the
  answer, so `ccd`'s `--add-dir` flags for every project cost a prompt per project on every launch. `ccd` now
  passes no `--add-dir`; sibling-project access comes from `permissions.additionalDirectories` in
  `~/.claude/settings.json` (a parent such as the home directory covers every project under it).

### Added

- `ccst doctor` warns when a configured session root (`CLAUDE_SESSION_TOOLS_REPO_ROOT`,
  `CLAUDE_SESSION_TOOLS_PROJ_ROOT`) is not equal to or under any `permissions.additionalDirectories` entry, and
  names the directory to add (check names `settings:additionalDirectories:<VAR>`).

## [4.1.2] - 2026-11-13

### Changed

- `~/.claude/projects` has one definition: `claude-code-usage`'s `--projects-dir` default and the hook
  transcript loader now use `lib/paths.claude_projects_dir()`, resolved at call time, instead of building the
  path themselves. A test fails if a second definition appears under `src/`.

## [4.1.1] - 2026-11-13

### Changed

- **`move_session.py --verify-only` now passes after a default MOVE.** The tombstone records appended to
  the source for the destination being verified (from the tombstone naming that destination to the end of
  the file) are excluded from the source's length, and the output prints
  `tombstone lines excluded from src: N`. The exit status after a MOVE with the tombstone enabled is now 0
  rather than 1, including for both copies of a source moved twice. Other source lines after the copy point
  still count and are reported as unexplained, with `RESULT : FAIL`.
- **The move-session liveness refusal ignores a process record whose pid has been reused.** The record's
  `procStart` is compared with the live process's start time, both read in UTC; a live process that started
  more than two seconds later is a different process, and the record no longer blocks a rename. A record with
  no usable start time still refuses while its pid is alive. Every refusal now names the record file and says
  it may be deleted if no Claude Code session is open.
- **`ccst move-session` exits 128 plus the signal number** when the script is killed by a signal, instead of
  a negative status that the shell turned into an unrelated number.
- `~/.claude/sessions` and `~/.claude/tasks` each have one definition: `lib/paths` gains
  `claude_live_sessions_dir()` and `claude_tasks_dir()`, used by `move_session.py`, `delete_sessions.py` and
  `claude_code_usage/session_names.py` in place of their own paths. `move_session.py` reads only the last 64 KiB of the transcript to confirm the picker-label
  append, so an invalid byte earlier in the history no longer turns a successful append into a traceback.

## [4.1.0] - 2026-11-13

### Added

- **`ccst telemetry recover HASH...`** recovers the command behind a `bash-security-review`
  `input_hash` (full hash, a prefix of at least 8 hex characters, or `sha256:`-prefixed). It re-hashes the Bash
  commands in the transcripts, main and subagent, of the sessions that fired each hash, and prints one
  compact tab-separated line per hash: a command only when it re-hashes exactly, otherwise the session and
  transcript it came from, or `unknown`. Each transcript file is read once per run. `--max-chars N`
  (default 200, `0` for no limit; a cut command ends in a marker giving how many characters were cut),
  `--scan-all`, `--projects-dir` and `--hooks-dir` are available. Like `update-command-cache list` it
  needs `CCST_FIRES_ACCESS=1`; that is a convention, not something bash-hard-deny enforces for this verb.
- **`update-command-cache list` previews each candidate's command** (truncated, for triage), and
  `--no-preview` skips the transcript read. `SKILL.md` now requires the full command
  (`ccst telemetry recover --max-chars 0 <sha>`) to be shown before `promote`, and passes the recovered
  text to `promote --preview`.
- **`ccst move-session <args>`** runs the bundled move-session script under the interpreter that has
  `cc-session-tools` installed, forwarding the arguments and exit code. `SKILL.md` and the in-session
  refusal recipe use it; the old `python3 <path>` form failed with `ModuleNotFoundError` on a
  `uv tool` install.

### Changed

- **A RENAME or MOVE+RENAME now sets the session's picker label itself.** `move_session.py` appends the
  `custom-title` and `agent-name` records for the new tag to the transcript the session resumes into,
  so the picker and status line show the new name on first resume with no `/rename` step. The record shape
  is pinned by a test because it is an undocumented Claude Code internal.
- **A tag-changing move-session operation now refuses while Claude Code holds the session**, even when run
  from a plain shell: a live process named in `~/.claude/sessions/<pid>.json`, or a transcript written in
  the last 30 seconds. Claude Code re-appends its own title after every prompt, which would otherwise
  silently undo the rename.
- **`move_session.py --verify-only` explains its line-count FAIL after a move.** The tombstone appended to
  the source makes it longer than the destination by design; the output now names the extra lines and says
  when the tombstone accounts for them, or that they are unexplained. The result and exit code are unchanged.
- `update-command-cache` run with no subcommand now behaves as `list` with previews, and its gate refusal
  prints a re-run command that works.
- The projects directory (`~/.claude/projects`) is resolved by one function in `lib/paths` instead of
  separate copies in `session_gc` and `sessions`.

### Removed

- **The `pending-rename` hook and the `.pending-rename` marker**, with its bash script, bats test and
  dispatcher module. Until the next non-exempt `ccst` command prunes the stale `settings.json` entry,
  session start prints an "unknown hook 'pending-rename'" warning. A session renamed under an earlier
  version still shows its old label: run `/rename <tag>` once inside it, then delete its leftover
  `.pending-rename` file.

## [4.0.2] - 2026-10-22

### Fixed
- The `extract-to-text` skill tests no longer fail with `FileExistsError` on machines whose PATH holds a dangling symlink in more than one directory (the PATH-hiding test helper now treats a dangling link as already present). The default `pytest` run exits 0 on such machines.

## [4.0.1] - 2026-10-22

### Fixed
- `mypy src` now exits 0 after `uv sync`: `pandas-stubs` is in the `dev` dependency group, so the ten `import-untyped` errors (missing stub packages, not code defects) no longer appear.

### Changed
- CI runs `mypy src` in the test job, so the type check stays clean.

## [4.0.0] - 2026-10-22

`pdata` record ids were SQLite integer rowids, assigned independently on each machine, so two
machines that both added records while forked could give the same id to two unrelated records.
`ccst pdata resolve` could only refuse those ("id collision") and leave a manual fix. Record ids
are now UUIDs: an id is never handed out twice, the same id on both sides is always the same
record, and a fork in which each machine added records is an ordinary per-record choice. Existing
databases need a one-time migration on every machine, from a plain terminal, following
`docs/pdata-uuid-migration-runbook.md`.

### Added

- **`ccst pdata migrate-uuid` (dry run by default, `--write` to execute; `--project NAME` or
  `--all-projects`).** Converts a format 3 (integer id) database to format 4 (UUID ids). On the
  first machine every integer id `N` becomes the UUIDv5 of `<project>:N` in `records`, every
  `ext_<group>` table and `pdata_verify_watermark`, live and soft-deleted rows alike, so every
  machine derives the same UUIDs; it refuses unless the database is converged with the published
  format 3 dump, no `claude` session is running in the project and the database is not locked;
  it backs up to `project-db/migration-backups/pdata-<project>-pre-4.0.0-<stamp>.db` first,
  verifies, records the `pdata-uuid-ids` marker and publishes the format 4 dump. A later machine
  adopts the published format 4 dump after checking its own format 3 state is the one that dump
  was migrated from, and refuses (naming the recovery) when it is not. Re-running is a no-op, and
  a run that stopped part way is finished by the next one. The dry run lists extension and
  content fields whose names suggest they hold record ids, which ccst cannot rewrite.
- **`ccst doctor` check `migration-to-4.0.0:pdata-uuid:<project>`.** FAILs while a project's
  database is format 3, naming `ccst pdata migrate-uuid --write` (from a plain terminal) and the
  runbook, and FAILs when the database format and the marker disagree. The `pending-migration`
  SessionStart hook reports the same projects, honouring `ccst doctor --mute`.
- **`install-everything.sh` migration banner.** After `ccst doctor`, the new
  `ccst pdata migration-notice` prints the migrate-uuid dry run and a framed banner listing every
  format 3 project, the exact commands and the runbook path, and saying to migrate before starting
  any `claude` session. Nothing is printed when every project is migrated; the script's exit status
  is unchanged (it now prints the banner even when `ccst doctor` fails, then exits with doctor's
  status).
- **`docs/pdata-uuid-migration-runbook.md`**, a terminal-only, per-machine checklist: step 0 on
  3.x (disable the pdata `ccsched` jobs, converge with `sync-check`), first machine, each later
  machine, expected output per command, troubleshooting by message, rollback and a final
  checklist.
- **Deterministic ids for session-output records.** The session-output watermark and each
  registered file get a UUIDv5 id derived from the project and the file, so two machines register
  the same file under the same id, and registering an already registered file is a no-op.

### Changed

- **BREAKING**: `pdata` record ids are UUID strings (`records.id TEXT PRIMARY KEY`, and `TEXT`
  `record_id` columns in `ext_<group>` and `pdata_verify_watermark`). New records get a UUIDv4.
  JSON output carries ids as strings, and listings order by `created_at, id` instead of `id`.
- **BREAKING**: `ccst pdata get/update/delete/restore --id` take a UUID, and
  `ccst pdata resolve --choice` takes `UUID=local|dump`; anything else is a usage error naming
  the value. `resolve.apply_resolution()` takes `{uuid_string: "local" | "dump"}`.
- **BREAKING**: the format 4 dump is published to `.pdata-db-dump/v4/` (`latest.sql`,
  `latest.sha256`, `archive/`) and starts with a `-- pdata_format=4` header; a migrated project's
  dump also records that it was migrated (`-- migrated_from_format=3`) and the format 3 vector
  clock it came from, which may be empty. Both files are written through a temporary file and a
  rename. The format 3 files directly under
  `.pdata-db-dump/` are never written, loaded or modified by 4.x, so a 3.x machine keeps working
  on them in isolation, and a rollback can return to them.
- **BREAKING**: a format 3 database is read-only until migrated. Every record-touching
  `ccst pdata` verb refuses with a message naming `ccst pdata migrate-uuid --write`; `rehydrate`,
  adopt-from-dump, `sync-check`, the `pdata-sync` hook and the pdata scheduled jobs report
  "migration pending" (not a fork, not an error) and change nothing. `migrate-uuid`,
  `migration-notice`, `sync-check` (status only), `verify`, `readiness-scan` and `ccst doctor`
  still run. `sync-check --all-projects` counts these projects as `migration-pending`; any other
  verb run with `--all-projects` (including the scheduled `dump`, `rehydrate` and
  session-output reconcile jobs) skips and names them, runs on every other project, and exits 1.
  The same holds for a database converted by a `migrate-uuid --write` run that did not finish
  (until a re-run records its marker), and for a project this machine has no database for while
  its only published dump is format 3: nothing creates a database for it until a machine holding
  the format 3 data has migrated it.
- `ccst pdata resolve`'s `dump` choice also copies the record's `created_at`.

### Removed

- The id-collision classification in `ccst pdata resolve` (`RecordDiff.id_collision` and its
  refusal): with UUIDs the same id on both sides is the same record, and records added on each
  side appear as one-sided records with an ordinary `local`/`dump` choice. Edit conflicts,
  delete-versus-update and group mismatches are classified as before.

## [3.16.2] - 2026-10-19

### Fixed

- **`compact-smart` now returns a single-line paragraph.** `/compact` takes one string, but the skill
  often produced several paragraphs or a nested bullet list in long sessions. Its wording now requires
  one line of plain prose with no line breaks or list markup, and the draft is shown for review as the
  literal `/compact <paragraph>` command.

## [3.16.1] - 2026-10-15

### Changed

- **README rewritten.** It now opens with the problems CCST solves, adds the required
  `CLAUDE_SESSION_TOOLS_REPO_ROOT` / `CLAUDE_SESSION_TOOLS_PROJ_ROOT` setup step and shell-function
  loading to the install instructions, and covers features it had omitted: `ccdapi`/`ccrapi`,
  every hook, multi-machine `pdata` sync, the session-name form of `ccmsg --to-session`, hand-edit
  backups for managed `CLAUDE.md` sections, configuration variables, upgrading and uninstalling.
  The bundled skill count is corrected to 26.

### Fixed

- The compare links at the foot of this file stopped at 2.1.0, so every later version heading was
  an unlinked reference and `[Unreleased]` compared against `v2.1.0`. They now cover every tagged
  version and `[Unreleased]` compares against the latest release.

## [3.16.0] - 2026-10-14

### Added

- **Hand-edited managed `CLAUDE.md` blocks are no longer overwritten silently.** `ccst claude-md
  install` (and the post-upgrade sync that runs it) now records a hash of each managed block it
  writes. When it is about to replace a block that is neither the current template nor what ccst
  last wrote, it first saves the block's text as a backup and prints a warning naming the section
  and backup id (stderr only during the automatic sync). If `sessions.db` is unusable the block is
  still replaced and the warning says the text could not be saved. `ccst claude-md uninstall`
  backs up a hand-edited block the same way before removing it.
- `ccst claude-md backups list` and `ccst claude-md backups show <id>` read the saved blocks.
- `ccst doctor` check `install:claude-md-drift` WARNs while a managed block is hand-edited, before
  the next install overwrites it.

### Notes

- The first install after upgrading has no recorded hashes, so every managed block that differs
  from the template is backed up once, including blocks that were merely out of date.

## [3.15.1] - 2026-10-14

### Changed

- The managed `workflow` section of `CLAUDE.md` now says every `ccd`/`ccr` session MUST have a
  `working/WORKLOG.md`, created as the first action and appended to incrementally with
  `yyyy-MM-dd HH:mm` entries, instead of only "keep it updated". A hand-edited copy of this
  paragraph was otherwise reverted by every upgrade.

## [3.15.0] - 2026-10-11

### Added

- **`extract-to-text` reads legacy `.doc` and `.xls`.** `.doc` goes through macOS `textutil` (plain
  text; an OLE2 file `textutil` cannot read is processed as a mislabeled `.msg`; elsewhere it fails
  with a clear macOS-only message). `.xls` goes through `xlrd` in the same shape as `.xlsx`, and an
  OOXML workbook named `.xls` is routed to the `.xlsx` path.
- **`extract-to-text` OCRs scanned PDFs.** When `pdftotext` finds no text, the PDF is run through
  `ocrmypdf`; a missing `ocrmypdf` fails with an install hint.

### Changed

- `.doc` is no longer routed to pandoc, which cannot read the legacy binary format.

## [3.14.0] - 2026-10-09

### Added

- **A new project starts with a `CLAUDE.md`.** The first `ccst pdata init` run for a genuinely new
  project (same trigger as the starter folders) writes `CLAUDE.md` with a `# <project>` heading
  and two sections: `Date format` (the date convention) and `Line endings` (LF, not CRLF, and the
  Python `csv` defaults to override). An existing project's `CLAUDE.md` is never created,
  overwritten or edited.

### Changed

- The first dry-run report for a new project now lists the seeded `CLAUDE.md` as `folder-owned`
  instead of "no files found".

## [3.13.0] - 2026-10-09

### Added

- **`ccmsg send --to-session` accepts a session name or a uuid prefix.** A session name
  (`YYYYMMDD-<tag>`) or a uuid prefix of at least 8 hex characters is resolved in the sessions
  store and the message is stored for the full uuid. A reference that matches no session, or
  several (a forked session lists its candidates), exits 2 and stores nothing.
- **`ccmsg read` prints the sender's full session uuid** on a new `from_uuid:` line.

### Changed

- A `--to-session` value that is neither a canonical uuid nor resolvable is now an error. Before,
  it was stored unchecked and could never be delivered.

## [3.12.2] - 2026-10-08

### Fixed

- **`ccst pdata readiness-scan` recognises compact timestamps** (`yyyyMMddTHHmm`,
  `yyyyMMddTHHmmss`, with an optional trailing `Z`). A column of them now raises `non-iso-dates`,
  and `mixed-date-formats` when mixed with ISO values; before, it raised nothing.

### Added

- A test pins every date format string under `src/` against an allowlist with a reason per entry
  (machine ISO 8601, identifier, backup stamp, human-facing ISO), so a new non-convention format
  fails the build.

## [3.12.1] - 2026-10-07

### Fixed

- **`ccmsg read` no longer fails on an unexpected `sent_at`.** A stored value not in the
  `yyyy-MM-ddTHH:mm:ssZ` shape is printed as stored.
- **The pdata date-field warning can no longer change a write's outcome.** If reading the schema
  for the check errors after the record is written, no warning is printed and the command keeps
  the write's status.

### Changed

- The `yyyy-MM-dd HH:mm UTC` rendering is defined once (`lib/timefmt.py`) and used by
  `ccst doctor`, the auto-sync failure message, the pdata cutover log and `ccmsg read`. Output is
  unchanged.

## [3.12.0] - 2026-10-07

### Added

- **`date-format` managed CLAUDE.md section.** `ccst claude-md install` (and so `install-everything`
  and the automatic sync) now also writes a `CCST:date-format` block stating the date convention:
  `yyyy.MM.dd` in filenames and folder names, long form only in a formal letter header,
  `yyyy-MM-dd` (and `yyyy-MM-dd HH:mm`) everywhere else, machine timestamps as ISO 8601, no mixed
  formats in one column, and the exemptions.
- **`ccst pdata readiness-scan` flags non-ISO date columns.** Dotted `yyyy.MM.dd` is now a
  recognised date format, so a column mixing it with ISO values raises `mixed-date-formats`. A new
  `non-iso-dates` finding kind reports any column holding a dotted, compact (`yyyyMMdd`),
  slash-separated or long-form value, including a column that uses one of them throughout. It is
  advisory: an 8-digit identifier that is a real date is flagged too.
- **`ccst pdata add` and `update` warn on non-ISO dates.** Writing a value that is not an ISO date
  form to a TEXT field whose name ends `_at` or `_date`, or whose description contains "date",
  prints a warning on stderr; the write still succeeds. Names ending `_text` and numeric fields
  are never checked.

### Changed

- **Times printed for people use `yyyy-MM-dd HH:mm`.** `ccst doctor` reasons, the auto-sync
  failure message and the pdata cutover log now print `yyyy-MM-dd HH:mm UTC` instead of
  `yyyy-MM-ddTHH:mm:ssZ`; the `clean-hook-sessions` table prints `yyyy-MM-dd HH:mm`; and
  `ccmsg read` prints `sent_at` as `yyyy-MM-dd HH:mm UTC`. Stored and exchanged timestamps are
  unchanged.

## [3.11.1] - 2026-10-05

### Fixed

- **`mypy src` now exits 0.** Fixed the 26 existing type errors it reported once the duplicate-`conftest`
  abort was out of the way (shadowed `except` variables, `str | None` narrowing in `ccs`, pandas
  typing, `Mapping` for read-only float dicts, a missing `TYPE_CHECKING` import). No behaviour
  change; the `None` states mypy flagged now raise a clear `RuntimeError` instead of a `TypeError`.

### Changed

- `mypy` and `pandas-stubs` are declared in the `dev` extra so the type check is reproducible.

## [3.11.0] - 2026-10-05

### Added

- **`ccdapi` and `ccrapi`**: like `ccd` and `ccr`, but the launched Claude Code session uses an
  Anthropic API key instead of the subscription. `-k <label>` selects the key; without it a numbered
  menu of labels is shown. Keys are read from `~/.config/ccst/api-keys` (override
  `CCST_API_KEYS_FILE`), format `label=key` per line, mode 0600 required, never echoed. A value-free
  template ships as `api-keys.example`.

### Fixed

- **`mypy src` no longer aborts on a duplicate `conftest` module** between two bundled skills'
  `tests/` directories; `[tool.mypy] exclude` skips those test directories.

## [3.10.6] - 2026-10-02

### Changed

- **Skill wording only, no code change.** `select-agent-model` now says it applies to every dispatch
  including ones other skills instruct, and notes `fable` is a valid family not to be used unless
  asked. `do-executor-critic-assessor-loop` says executing an OpenSpec `tasks.md` belongs to
  `openspec-apply-change`. `pm-pdata-do-audit-and-prepare-to-migrate` uses the
  `resolve-onedrive-conflicts` scanner's `action` field, `low_confidence` tier and `--script-out`
  delete script. `pm-pdata-do-manual-migration`'s description is marked deprecated.

## [3.10.5] - 2026-10-01

### Fixed

- **`ccst pdata init --write` no longer overwrites an existing file with a pointer stub.** The
  pointer written where a migrated CSV used to be (`<stem>.md`) silently truncated any real `.md` of
  the same name beside it, losing narrative documents that lived only in the project tree. Cutover
  now never overwrites, follows, moves or deletes anything at a pointer path: an occupied path (a
  real file, a directory, a symlink, an unreadable file) sends the pointer to
  `<original file name>.pdata-pointer.md` (for example `things.csv.pdata-pointer.md`, unique per
  source file so `a.csv` and `a.json` never clash), and if that is occupied too the pointer is skipped
  with a `WARNING:` while the data is still migrated. Only a regular file that is the entry's own
  generated pointer (heading, blank line, body line; BOM and CRLF tolerated) is rewritten in place; a
  hand-edited pointer is preserved.
- The dry-run report lists every pointer-path collision, including collisions between entries that
  share a stem, before `--write` is run. `--write` prints each substitution or skip as it happens,
  lists them in its report, and records them in the `.pdata-migrated/MANIFEST.md` line. A skipped
  pointer does not change the exit status. `--leave-no-pointer-files` is unchanged.
- `cutover.archive_entries` now returns the per-entry pointer outcomes and takes an optional
  `on_pointer` callback; `cutover.plan_pointers` computes them without touching the filesystem.

## [3.10.4] - 2026-10-01

### Fixed

- **The context-window warning no longer presents a guessed window as fact.** When the session's
  model id is not in `model_info`'s table (an unknown id, a dated snapshot of an unknown id, or no
  id at all), the message now says the window is ASSUMED to be 200k tokens and may be much larger,
  quotes the exact id (or says none was recorded), marks the percentage unreliable, states that the
  dollar estimate uses the assumed default $0.50/MTok cache-read price, and tells you to add the id to
  `src/hooks/model_info.py` or refresh the installed ccst (`uv tool upgrade cc-session-tools` for a
  PyPI install, `uv tool install --reinstall <checkout>` for a local one). The old "an unrecognized
  model's 200k-token window" wording is gone; known models keep their message unchanged. The id is
  shown with unusual characters replaced by `?` so a corrupt transcript value cannot break the
  quoted lines.
- A `claude-sonnet-5-5` session reported as "~81% of an unrecognized model's 200k-token window" came
  from an installed ccst 3.9.1 that predates the 3.10.2 table update, not from a missing row:
  upgrading the install is the fix for that case, and the new message says so.
- `model_info.display_name` now raises `KeyError` for an unknown id instead of returning a made-up
  name; use the new `model_info.is_known` first.

## [3.10.3] - 2026-09-29

### Fixed

- **`claude-code-usage` cost figures now use Anthropic's published prices.** The pricing table
  priced Opus 4.5-4.7 at the old $15 input / $75 output rate, Haiku 4.5 at $0.80 instead of $1, and
  had no Claude 5.x rows: Opus 5.x and Opus 4.8 fell back to that $15/$75 row, Sonnet 5 / 5.5 to
  Sonnet 4.6's $3/$15, and Fable 5 / 5.1 and Mythos 5 were costed at $0. Every current model now
  has its published input, output, 5-minute and 1-hour cache-write and cache-read rate (checked
  against https://platform.claude.com/docs/en/about-claude/pricing on 2026-09-29), including Fable
  5.1 / Mythos 5.1's $0.25 and Opus 5.5's $0.20 cache reads. Every requested model id was on that
  page, so no price here is assumed. Existing reports' dollar figures change accordingly (Opus
  4.5-4.8 and Sonnet 5.x down, Haiku 4.5 up, Fable/Mythos from $0); token totals and the ccusage
  token reconciliation are unaffected.
- A dated snapshot id (`<id>-YYYYMMDD`) is now priced as its undated model, so
  `claude-opus-4-20250514` keeps the Opus 4 price.
- An id with no row is priced as its family's newest model only when it looks like
  `claude-<family>-...` (Fable, Mythos, Opus, Sonnet, Haiku), and each report now logs a warning
  naming every model priced that way. Unlisted Claude 3 ids and non-Claude ids are reported as
  unpriced (cost 0, with the existing warning) instead of getting a newer model's price.
- `<synthetic>` entries (Claude Code's zero-usage stubs, e.g. a usage-limit notice) cost $0 and no
  longer trigger the "no pricing for models" warning on every report.
- **The context-window warning no longer goes silent after a `<synthetic>` entry.** When a
  session's last assistant entry was a `<synthetic>` stub, the hook read its all-zero usage as the
  context size and stayed quiet however large the context was. It now measures the last real
  assistant response.
- The warning's "~$/turn in cache reads" estimate now uses each model's published cache-read price
  instead of 0.1x an input price, which was wrong for Sonnet 5 / 5.5 ($2 input, not $3), Opus 5.5
  ($4, cache reads 0.05x) and Fable 5.1 (cache reads 0.025x). The warning also recognises
  `claude-mythos-5-1` (1M-token window).

### Changed

- `pm-pdata-do-init`'s `file_path_column` pitfall now also says that a column documented to use
  multiple or shorthand path notations is unsafe to map to `file_path_column` at all; map it to a
  plain named TEXT field instead.

### Known, not changed here

- Cost reports do not model the 1.1x US-only inference multiplier, fast-mode pricing or batch
  discounts.

## [3.10.2] - 2026-09-29

### Fixed

- **The context-window warning now recognises Sonnet 5.5, Opus 5.5 and Fable 5.1.** Their ids
  (`claude-sonnet-5-5`, `claude-opus-5-5`, `claude-fable-5-1`) were missing from
  `hooks/model_info.py`, so a Sonnet 5.5 session at 266k tokens was told it was at "133% of an
  unrecognized model's 200k-token window" instead of about 27% of its 1M-token window. The three
  ids get 1,000,000-token windows and proper names. Their per-turn cost estimate reuses each
  family's existing input price (Sonnet $3, Opus $5, Fable $10 per million tokens) - an
  assumption, not a published figure; it only feeds the rough "~$/turn" estimate.
- A dated snapshot id (`<known-id>-YYYYMMDD`) now resolves to its undated model. This replaces the
  Haiku 4.5 prefix rule, so an id that merely begins with a known id (for example
  `claude-haiku-4-5-garbage`) is now unrecognized like any other unknown id.

### Known, not changed here

- `claude_code_usage`'s pricing table disagrees with this module (Opus 4.x/5.x priced at the old
  $15 input, Haiku 4.5 $0.80 vs $1.00) and has no Fable/Mythos 5.x rows, so cost reports
  overstate Opus and report zero for Fable.
- The warning hook counts zero tokens when a session's last assistant entry is a `<synthetic>`
  stub, going silent for that turn.

## [3.10.1] - 2026-09-29

### Fixed

- **`ccst pdata init --write` no longer leaves rows live when something goes wrong after inserting
  them.** A `file_path` string the operating system rejects (for example `File name too long`,
  reachable when a `file_path_column` maps a column holding brace-expansion shorthand) made the
  verification's existence check raise `OSError`, which escaped `write()` past its rollback: every
  imported row stayed live with no cutover, and recovery meant soft-deleting each row by hand.
  Now:
  - that `OSError`, and any error re-counting a source file for the parity check, is a
    verification failure reason and the run rolls back as usual;
  - any other unexpected error (including Ctrl-C) between the first insert and the backup rolls
    the run's rows back and then re-raises unchanged. A rollback that itself fails no longer hides
    the original error: the record ids still live are printed and attached to it;
  - a failure part-way through cutover keeps the rows of entries whose source was already moved
    into `.pdata-migrated/` and marks them migrated, and rolls back the rest. Previously the rows
    stayed live with the manifest unmarked, and a rerun imported every row a second time without
    error.
- The report that `--rehearse` wrongly takes the adopt-from-dump branch was already fixed in 3.9.1.

## [3.10.0] - 2026-09-29

### Added

- Skill `pm-pdata-do-update-project-docs`: after `ccst pdata init --write`, rewrites stale
  flat-file references in a project's `CLAUDE.md` and other top-level docs to name the pdata
  record_group and `ccst pdata` command, and reports folder-layout drift without acting on it.
- Skill `pm-pdata-do-update-consuming-skills`: after `ccst pdata init --write`, finds skills that
  literally reference the project's old flat-file paths, rewrites direct reads/writes to
  `ccst pdata` commands, and flags anything that cannot be rewritten mechanically.
- `pm-pdata-do-init` now ends a successful `--write` by running both skills, in order, each in a
  fresh-context subagent.

### Changed

- `ccst pdata init` now names the two skills (with a fresh-context reminder) instead of printing
  prompt-file paths.
- The two skills need `ccst skills install` (or a reinstall) on each machine to appear in
  `~/.claude/skills/`.

### Removed

- The bundled `prompts/` directory (`pdata-migration-claude-md-update.md`,
  `pdata-migration-skills-update.md`), its packaging entries, and the prompt-discovery code. Their
  procedures are the two new skills.

## [3.9.2] - 2026-09-29

### Fixed

- **Upgrading a pre-3.0.0 `sessions.db` with the legacy flat-file import still pending no longer
  crashes with `table sessions has no column named uuid`.** The import (`ccst sessions migrate`,
  step 1 of `ccst migrate all`, and what `ccst doctor` tells you to run) writes uuid-keyed rows,
  but only `ccst sessions migrate-uuid --write` adds that column, and nothing ordered the two - the
  import failed part-way, after already writing tags and mutes. Now:
  - `ccst migrate all` rebuilds a pre-uuid `sessions.db` first (existing backup and lock guard),
    then imports. If the rebuild fails or is refused, only the sessions import is skipped; the other
    steps still run and the closing line names the failed step.
  - The standalone `ccst sessions migrate` refuses before touching anything (also under
    `--dry-run`), naming `ccst sessions migrate-uuid --write`. A missing file or missing `sessions`
    table is not refused; a corrupt file exits cleanly.
  - `ccst sessions migrate-uuid` names any missing `sessions` column instead of crashing, accepts
    a table without `updated_at` (absent from v1.0.0 through v2.12.x), treats a database with no
    `sessions` table as nothing to rebuild, and records the completion marker without rebuilding
    when the table is already uuid-keyed (previously a forked table crashed with a UNIQUE error
    after writing a backup).
  - `ccst doctor`'s `migration-to-1.0.0:sessions` and `migration-to-3.0.0:sessions-uuid` findings
    read the same `sessions.db` (they previously resolved it from different environment
    variables) and say that `ccst migrate all` performs the rebuild and the import in order.

### Added

- `tests/test_sessions_db_migration_chain.py`: pins the two shipped pre-3.0.0 `sessions.db`
  schemas (copied from v1.0.0 and v2.14.1) and the rebuild-then-import upgrade path. Its docstring
  explains that a failure there means the schema changed and later migration steps' tests need
  updating too.

## [3.9.1] - 2026-09-29

### Fixed

- `ccst pdata init --rehearse` no longer wrongly reports "adopt from dump" for a project that is
  already migrated on this machine. The adopt-vs-classify decision now checks the real per-project
  `.db` even during a rehearsal (a `cp -r` rehearsal copy never contains it, so the sandbox always
  looked empty), so rehearsing an already-onboarded project produces a real classification report.

## [3.9.0] - 2026-09-29

### Added

- `ccst claude-md install`/`uninstall` now manage a registry of independently-installable
  sections in the global `CLAUDE.md`, selected with a repeatable `--section {messaging,workflow,
  agents,confirm-gate}` (omit for all four). `messaging` is the existing inter-session-messaging
  block, unchanged. Three new sections: `workflow` (the `working/` -> `out/` draft-then-finalize
  convention, keeping `working/WORKLOG.md` current for `worklog-guard`, and not discarding a
  user's concurrent edits), `agents` (the `agents/<tag>--<slug>/` subagent working-folder
  convention, the `<session-tag>: ` prompt prefix, and pointers to the `select-agent-model` and
  `do-executor-critic-assessor-loop` skills), and `confirm-gate` (how the `confirm-8digit` hook
  and `generate-8digit-code` skill work together, and that only a code the user types themselves
  counts as confirmation).
- README rewritten from scratch against a full source-code survey, with a quickstart, one section
  per subsystem, and a sampling of real usage patterns.

### Fixed

- `do-executor-critic-assessor-loop`'s `SKILL.md` no longer points at `agent-usage.md` (a personal,
  unshipped file) for the agent-folder contract - it now points at the shipped `agents` CLAUDE.md
  section.
- The `session-tag` hook's `SessionStart` message no longer tells the model to follow an undefined
  "CLAUDE.md startup flow" or produce a "hooks report" - neither exists in this package.

## [3.8.0] - 2026-09-21

### Added

- `ccst pdata readiness-scan --project NAME [--format markdown|json] [--path PREFIX]
  [--findings-only]`: a deterministic, read-only scan of a project's CSVs for the mechanical
  pdata-migration blockers (`ragged-rows`, `bad-header`, `mixed-date-formats`, `mixed-separators`,
  `machine-paths`, `null-strings`, `duplicate-rows`, `comment-rows`, `repeated-header`,
  `no-unique-column`, `bom`, `crlf`, `unreadable`) plus a per-file inventory and unique-column
  facts. Findings carry counts and data-row numbers, never cell text. It scans exactly the CSVs
  `ccst pdata init` would classify and exits 0 whenever the scan ran.

### Changed

- `pm-pdata-do-audit-and-prepare-to-migrate` runs the scan first, gives each audit agent only its
  own domain's slice, limits agent checklists to judgement checks (naming multi-schema files and
  comma/semicolon list columns as the scan's blind spots), and dispatches parallel agents only for
  more than three domains. `SKILL.md` went from 14442 bytes / 199 lines to 10574 bytes / 162 lines; the
  row_id-instability warning, checkpoint-table split and Phase 5 manifest layout are unchanged.
  The saving claimed is fewer, exactly-derived facts per audit; a live audit's token cost was not
  measured.

## [3.7.1] - 2026-09-21

### Fixed

- `ccst hooks install` / `ccst install-everything` no longer prints the Hooks step as a table whose
  unbounded Description column hard-wraps at the screen edge. Each hook is now a record: a
  `name  status` line, an indented `Events:` line, then the description word-wrapped to the terminal
  width (`COLUMNS`, else the real terminal, else 80; never below 40). A hook registered for several
  events (`catchup`, `messaging-deliver`, `pdata-sync`) is one record, with `(new)` marking the
  events that would be added when it is only partly installed. The column-title row and dashed rule
  are gone.
- The wrapper shared with `ccst doctor` no longer splits paths, hyphenated names or backticked
  commands mid-token (previously `.pdata-` / `migrated`); a single token longer than the width now
  overflows instead. `ccst doctor`'s fixed `Tip:` line is wrapped too.

## [3.7.0] - 2026-09-20

### Added

- `ccst doctor` checks `deps:bun` and `deps:ccusage` (WARN, never FAIL) for the optional bun /
  ccusage dependency of `claude-code-usage reconcile`, with the install command and a distinct
  "installed but not on PATH" state, so an upgrade on an existing machine surfaces a missing install.
- `bash-security-review` reviewed-script allowlist: a single simple invocation of a project script
  (`python3 x.py`, `uv run x.py`, `./x.sh`, ...) whose content hash matches an allowlist entry is
  allowed with no `claude` call, whatever its arguments. Entries are added automatically after a
  `safe` review that included the script's content, only for scripts inside the project (never under
  `cc-sessions/`) and never for heuristic-flagged commands. Heuristic hits always escalate; a hash
  mismatch re-reviews and tells you. New `ccst hooks allowlist list|add|remove|verify`; store is a
  new `script_allowlist` table in `command-cache.db` (additive).
- `scripts/measure_review_call.py`: reproducible token/verdict measurement for the review call.

### Changed

- `claude-code-usage` finds `ccusage` in bun's global bin directory (`$BUN_INSTALL/bin`, default
  `~/.bun/bin`) when it is not on `PATH`, so non-interactive shells work without a shell-rc edit.
- `analyse-cc-usage` skill setup now has explicit bun-install, `PATH` and verification steps that
  work on macOS and Linux/WSL.
- `bash-security-review`'s `claude -p` call is slimmed (no skills, MCP, tools, user/project
  settings or CLAUDE.md, custom system prompt with a verdict rubric, empty working directory,
  `--no-session-persistence`): measured ~51k tokens down to ~770 per review with the same
  SUMMARY/RISKS/VERDICT format and the same verdicts on 11 of 12 reference commands (the twelfth,
  an obfuscated pipe-to-shell, is now rated `suspicious` rather than `safe`). Review sessions are
  no longer persisted, so they stop accumulating for `clean-hook-sessions`.

## [3.6.1] - 2026-09-18

### Changed

- Version bump only; no code changes since 3.5.3. The `v3.6.0` release tag was cut while
  `pyproject.toml` still said 3.5.3, so the release workflow published 3.5.3 to PyPI and no 3.6.0
  build exists. 3.6.1 is the first release whose version matches its tag; 3.6.0 was never
  published.

## [3.5.3] - 2026-09-18

### Fixed

- `update-command-cache`'s script no longer fails with `ModuleNotFoundError: No module named
  'hooks'` when run through an interpreter that actually has `cc-session-tools` installed - its
  own `sys.path` bootstrap computed a nonexistent directory and did nothing useful; `hooks` and
  `cc_session_tools.lib` are ordinary top-level installed packages (like `hooks.stats`, exposed via
  the `cccs-stats` console-script entry point) that need no path manipulation at all. A bare system
  `python3` with the package not installed still fails, as expected - `SKILL.md` now documents
  finding the right interpreter from `ccst`'s own console-script shebang.
- `update-command-cache`'s `SKILL.md` and the script's own module docstring documented a
  flag-based CLI (`--list` / `--remove <sha>` / `--flip <sha> <verdict>`) the script never
  implemented - it takes `list` / `remove` / `flip` / `promote` subcommands. Docs now match.
- `update-command-cache`'s `SKILL.md` documented the cache database at
  `~/.cache/claude/logs/command-cache.db`; corrected to the real path,
  `~/.local/share/claude/command-cache.db` (overridable via `CCST_CACHE_DB`), and dropped the
  undeliverable "command preview" promise (`telemetry_events` only ever stored a SHA-256 hash) in
  favor of documenting the actual manual recovery step.

## [3.5.2] - 2026-09-13

### Changed

- Renamed eleven `CCCS_*`-prefixed environment variables to `CCST_*`, since CCST's own code
  defines and parses each of them - the `CCCS_` prefix was an inconsistency introduced piecemeal
  over time, not a deliberate signal (compare the already-correct `CCST_SCREENSHOT_DIR` /
  `CCST_NO_AUTO_SYNC`, and `NOTIFY_EMAIL`/`TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID`, which were
  never `CCCS_`-prefixed despite also being deployment-supplied). No default, parsing rule, or
  fallback changes - name only. `CCCS_ALLOW_MAIN` is unaffected (parsed entirely by a
  CCCS-authored bash script, not CCST). Old name -> new name:
  - `CCCS_ENFORCE_8DIGIT` -> `CCST_ENFORCE_8DIGIT`
  - `CCCS_MARKERS_DIR` -> `CCST_MARKERS_DIR`
  - `CCCS_ALLOW_STALE_WORKLOG` -> `CCST_ALLOW_STALE_WORKLOG`
  - `CCCS_USE_COMMAND_CACHE` -> `CCST_USE_COMMAND_CACHE`
  - `CCCS_CACHE_DB` -> `CCST_CACHE_DB`
  - `CCCS_CLAUDE_BIN` -> `CCST_CLAUDE_BIN`
  - `CCCS_REVIEW_MODEL` -> `CCST_REVIEW_MODEL`
  - `CCCS_REVIEW_TIMEOUT` -> `CCST_REVIEW_TIMEOUT`
  - `CCCS_HOOKS_DIR` -> `CCST_HOOKS_DIR`
  - `CCCS_FIRES_ACCESS` -> `CCST_FIRES_ACCESS`
  - `CCCS_CONFIRM_8DIGIT_GATED_TOOLS` -> `CCST_CONFIRM_8DIGIT_GATED_TOOLS` (introduced in 3.4.0,
    less than 24 hours old - no backward-compatible fallback added for any of these eleven, since
    this configuration surface has one real deployment, updated alongside this release)

## [3.5.1] - 2026-09-13

### Fixed

- `ccst skills install` (and therefore `install-everything` and the `ensure_synced` auto-sync
  path) now removes a dangling, tool-managed symlink under `~/.claude/skills/` left behind when a
  bundled skill is renamed or removed - a rename now self-heals the same way a hook rename already
  did via `prune_stale_hooks`. Previously `ccst doctor`'s `check_no_stale_skill_symlinks` could
  only WARN and suggest a manual `rm`; every `pm-pdata-*` rename since 3.3.0 left exactly this kind
  of orphaned symlink behind on any machine that had the old name installed. A dangling symlink
  pointing outside this package's bundled skills source, or a non-symlink entry, is left untouched.

## [3.5.0] - 2026-09-12

### Added

- New skill `extract-pptx`: extracts slide text, tables, speaker notes, OCR of embedded images,
  and embedded file objects from `.pptx` files, plus an optional sibling PDF render - ported from
  `claude-code-config-sync`, which had it as a generic, non-personal skill misplaced in a personal
  dotfiles repo.
- New skill `extract-to-text`: a generic multi-format document-to-markdown extractor -
  `.docx`/`.doc`/`.rtf`/`.odt` via `pandoc -t markdown` (never `python-docx` `.paragraphs`, which
  never descends into tables and can silently produce an empty result for a table-only document),
  `.pptx`/`.pptm` by delegating to `extract-pptx`, `.eml`/`.msg`, `.pdf`, `.xlsx`, and plain-text
  passthrough. Checks the real file signature rather than trusting the extension alone (catches a
  `.msg`/`.url` mislabeled `.docx`), and always reports empty output as a distinct failure status,
  never a silent success.

## [3.4.0] - 2026-09-12

### Changed

- The 8-digit confirmation gate's (`confirm-8digit`) gated-tool allowlist is now read from the
  `CCCS_CONFIRM_8DIGIT_GATED_TOOLS` environment variable (comma-separated tool names) instead of
  a hardcoded list baked into this public package - CCST ships with no default gated tools; set
  the variable in your own shell profile / config to restore protection for the tools you want
  gated. The previously hardcoded list no longer applies.
- Reworded the `pm-pdata-do-init` and `pm-pdata-resolve-conflicts` skills to generic
  second-person phrasing, removing personally-identifying wording that had no place in a
  publicly-published package. No change in instructional meaning.

## [3.3.3] - 2026-09-12

### Fixed

- `ccst doctor`'s WARN/FAIL output (including the `--drift` report) no longer hard-wraps long
  reason text into a ragged, hard-to-read run-on - each result now prints as `[STATUS] name` on
  its own line, followed by the reason as an indented paragraph wrapped to the detected terminal
  width (`shutil.get_terminal_size()`, falling back to 80 columns for non-tty output such as the
  scheduled drift-monitor job). Affects every check category equally, since skills, hooks,
  data-store, and pdata-init checks all share the same formatter.

## [3.3.2] - 2026-09-07

### Changed

- Renamed the `pm-project-init` skill to `pm-pdata-do-init`, completing the `pm-pdata-*` family's
  move to consistent imperative naming (started in 3.3.1). No compatibility alias for the old
  `/pm-project-init` slash command. Every currently-live cross-reference is updated: the other
  bundled `pm-*` SKILL.md files, source docstrings, a user-facing dry-run report string in
  `ccst pdata init`'s output, and the `cli/bundled-pm-skills`/`pdata/migration-guidance` main
  specs.

## [3.3.1] - 2026-09-07

### Changed

- Renamed three bundled skills for a consistent imperative naming style across the `pm-pdata-*`
  family, with no compatibility alias kept for the old slash commands:
  - `pm-pdata-do-migrate` → `pm-pdata-do-manual-migration` (clarifies it's the manual/deprecated
    fallback, not the tool-native `ccst pdata init` route)
  - `pm-pdata-conflict-resolution` → `pm-pdata-resolve-conflicts`
  - `pm-pdata-schema-design` → `pm-pdata-design-schema`
- Fixed pre-existing drift in the `cli/bundled-pm-skills` spec, which still named the pre-3.1.0
  `pm-pdata-audit`/`pm-pdata-migrate` identifiers rather than the current skill names.

## [3.3.0] - 2026-09-07

### Added

- `ccst pdata init --write` now leaves a Markdown pointer file at each migrated entry's original
  path by default (record_group, field/schema table, an example query command, and any preserved
  preface text) - so anything else in the project citing the old path by name finds a live
  signpost instead of a silent 404. Pass the new `--leave-no-pointer-files` flag to suppress this.
- The dry-run classification report now flags a `db-owned` entry whose proposed field names read
  as garbled sentence fragments rather than real column names (a garbled/prose CSV header row) as
  worth double-checking before `--write`.
- `pm-pdata-do-migrate`'s `SKILL.md` now leads with a deprecation notice and an explicit
  user-confirmation gate: `ccst pdata init` (via `pm-project-init`) is the standard, tool-native
  migration mechanism, and this skill proceeds only as a fallback the user has explicitly
  confirmed they need. `pm-pdata-do-audit-and-prepare-to-migrate`'s `SKILL.md` now states its
  readiness manifest feeds `ccst pdata init`/`pm-project-init`, not this fallback, by default.
- `pm-project-init`'s `SKILL.md` documents several pitfalls and recipes reverse-engineered from a
  real-world migration: a garbled-CSV-header failure mode and fix recipe, the
  `file_path_column`-relative-to-a-subfolder pitfall, the `content_column: null` default caveat, a
  recipe for value transforms the generic importer can't express, the expectation that a real
  migration is iterative (multiple `--write` rounds are normal), and two deferred-file review
  criteria (a read-only-by-convention folder; wholesale-replacement vs. append-only growth).
- The two shipped post-write prompts (`pdata-migration-claude-md-update.md`,
  `pdata-migration-skills-update.md`) and `ccst pdata init`'s own CLI output now state that a
  dispatched `Agent` subagent is an acceptable substitute for a literal new `claude -p` session -
  what matters is a fresh context, not literally a new process.

### Fixed

- `ccst pdata init --write` no longer risks rolling back legitimate new imports on a second/later
  `--write` round. A successfully cut-over manifest entry is now marked with a `migrated_at`
  timestamp and skipped by any later `--write`, instead of being re-attempted (and failing, since
  its source was already archived) alongside genuinely new entries in the same rollback decision.
  A `db-owned` entry with no `migrated_at` whose source is nonetheless missing now fails with a
  specific, actionable error instead of a generic `FileNotFoundError` buried in the rollback
  reasons list.

## [3.2.1] - 2026-09-06

### Added

- `pm-project-layout-reference` skill now documents a shared `<file type>` vocabulary
  (`summary`/`transcript`/`audio`) for `meetings-and-calls/` filenames, promoting `audio` from
  one project's local documentation to the cross-project reference. Other project-specific
  values (`analysis`, `transcript-whisper`, `reasoning-summary`, `notes-email`) are noted as
  precedented extension examples rather than promoted. Takes effect for other sessions only after
  a reinstall (`uv tool install --reinstall cc-session-tools` or equivalent).

## [3.2.0] - 2026-09-06

### Added

- New bundled skill `compact-smart` (`/compact-smart`). Drafts the compaction-preservation
  paragraph the user otherwise asks for by hand before most `/compact` calls - decisions and
  their rationale, file/PR/branch pointers, standing constraints, and outstanding tasks split
  into "Claude's next steps" vs. the user's own to-dos - shows the draft for
  confirmation/edits, then hands back the exact `/compact <text>` command to run. Does not
  invoke `/compact` itself (that command is excluded from what a skill can invoke). Refreshes
  the session's `working/WORKLOG.md` if one already exists (never creates one), which also
  clears the existing `worklog-guard` PreCompact hook's staleness gate for the command it
  hands back.

## [3.1.0] - 2026-09-06

### Added

- `confirm_8digit`'s 8-digit confirmation gate now pushes a Telegram notification (via the
  existing `send_telegram()` helper) whenever it blocks or warns a gated tool call, so the
  outcome reaches the user even when they're away from the terminal. Best-effort - a Telegram
  failure never changes the gate's exit code or stderr message.
- `ccmsg list` now shows each message's relative age (e.g. "3m ago", "2h ago"), using the same
  `relative_age` helper (promoted from a private `_relative_age`) the delivery digest already
  used.
- `ccst doctor` gains a `skills:stale:<name>` WARN check for a `~/.claude/skills/` symlink whose
  target no longer exists - the case a bundled skill's rename or removal leaves behind. General,
  not special-cased to any particular skill.

### Fixed

- `ccst pdata schema add-field` no longer silently drops a type change when re-run against an
  existing field with a different `sql_type` - it now rejects the rerun with a message naming
  both types. (Re-running with the *same* type, optionally updating only the description,
  still succeeds exactly as before - that idempotent behavior is unchanged and is now documented
  in the command's own `--help` text.)

### Changed

- Two bundled skills are renamed for clarity: `pm-pdata-audit` -> `pm-pdata-do-audit-and-prepare-to-migrate`,
  `pm-pdata-migrate` -> `pm-pdata-do-migrate`. Same content, same directories under
  `src/cc_session_tools/skills/`, only the names changed.

## [3.0.0] - 2026-09-06

`sessions.db`'s `sessions` table (the table `ccl`/`ccs`/`ccr` list and resume from) has always
been keyed by `(project_dir, basename)` - no `uuid` column. Ctrl-L-Ctrl-L forking a session
produces a second live session that keeps the same tag/basename, so its SessionStart/Stop hook
writes silently overwrote the first fork's row: two live sessions, one row, only the more
recently active fork ever visible. There was no way for `ccl`/`ccs` to show that a fork existed
at all. This release makes the table uuid-aware so every fork persists as its own row.

### Added

- **`ccst sessions migrate-uuid` (dry-run by default, `--write` to execute).** Rebuilds the
  `sessions` table's primary key from `(project_dir, basename)` to
  `(project_dir, basename, uuid)`. This is a genuine table rebuild - SQLite cannot extend a
  primary key via `ALTER TABLE` - not an additive migration: it takes a pre-migration backup
  (`~/.local/share/claude/migration-backups/sessions-pre-3.0.0-<timestamp>.db`) before touching
  anything, refuses to run while another process holds a write lock on `sessions.db` (close any
  running `claude` sessions first), and backfills each existing row's uuid from its transcript's
  `custom-title` record. A row with no matching transcript is never guessed at - it is recorded
  in a new `sessions_migration_ambiguous` sidecar table instead, and self-heals automatically the
  next time that session is genuinely opened again (or can be inspected/resolved by hand - see
  `ccst repair sessions --uuid` below). A row with *more than one* matching transcript is treated
  as a genuine fork - each becomes its own row.
- **`ccst doctor` `migration-to-3.0.0:sessions-uuid` check.** FAILs when `sessions.db` still has
  the pre-3.0.0 schema, naming the exact `ccst sessions migrate-uuid --write` command to run. A
  brand-new `sessions.db` (3.0.0's own schema from the moment it is created) is never flagged -
  it has nothing to migrate.
- **`ccst repair sessions --uuid`.** Lists rows the migration's backfill could not resolve
  (`sessions_migration_ambiguous`); `--execute` re-attempts resolving each from its transcripts
  now (a session discovered since the migration may resolve cleanly today); `--forget
  PROJECT_DIR BASENAME` discards one outright.
- `ccl`/`ccs --order-by opened|active` now shows every fork of a tag as its own line, each with
  its own uuid (short prefix), timestamp, and transcript size - sourced from that fork's own
  `<uuid>.jsonl`, not the directory the forks share. `ccst sessions list` (table and `--json`)
  now includes a `uuid` column/field on every row.

### Changed

- **BREAKING**: `sessions.db`'s `sessions` table primary key is now `(project_dir, basename,
  uuid)`. **A migrated `sessions.db` is not readable or writable by any CCST version before
  3.0.0** - the old code's `ON CONFLICT(project_dir, basename)` upsert raises a SQLite error
  against the new key, which existing hook error-handling swallows to stderr only, so a
  downgraded or mixed-version machine silently stops recording session activity. Rolling back
  means restoring the pre-migration backup the migration writes automatically. Each machine
  migrates independently (`sessions.db` is machine-local by design, never synced) - a two-laptop
  setup will hit the `ccst doctor` FAIL on each machine separately, on whatever day that
  machine's CCST is upgraded, and each machine's backfill quality depends on its own local
  transcript set.
- `ensure_session_row`/`touch_last_opened`/`touch_last_active` (`lib/sessions_db.py`) now take a
  required `uuid` keyword argument. `delete_session_row` now removes every fork of a tag
  together (they share one `cc-sessions/<basename>/` directory); a new
  `delete_session_row_exact` removes exactly one fork's row where that distinction matters
  (`move_session.py`, which re-keys only the one transcript it actually moves).
- `ccd`'s safety-net `sessions.db` row insert (for the rare case a SessionStart hook never
  fires) is removed: a row's key now includes the session's real uuid, which `ccd` cannot know
  before it execs into `claude`. The SessionStart hook remains the sole writer of a session's
  first row; if hooks are fully disabled, the session simply does not appear until that is
  fixed, same as today's fully-disabled-hooks case.
- `ccst sessions migrate` (the pre-1.0.0 flat-file-to-sessions.db import) also now resolves a
  uuid per migrated session via its transcript, for the same reason - it too predates
  uuid-aware `sessions.db`.
- `install_sync`'s auto-sync is now exempt for the whole `sessions` noun (`migrate`,
  `migrate-uuid`, `list`), matching `doctor`/`repair`/`migrate`'s existing exemption - an
  auto-apply racing the schema rebuild, or writing to `sessions.db` mid-migration, is exactly
  the concurrency hazard the migration's own guard exists to prevent.

### Removed

- `TODO.md`. Every section it held has been disposed of: the `notify-user` skill and `ccmsg`
  dead-letter items are rescoped into smaller tasks tracked for the next release; the
  pending-rename backlog was resolved and cleared; the `enforce-git-branch-policy.sh` hardening
  item was handed off to `claude-code-config-sync`, which owns that hook; the `pdata reorganize`
  connection-reuse item was dropped as not worth doing. Follow-up work is now tracked via Claude
  Code's persistent cross-session task list instead of a repo file.

## [2.14.0] - 2026-09-05

### Added

- `ccst pdata init` now scaffolds `correspondence/`, `meetings-and-calls/`, and `workstreams/`
  starting folders the first time it runs for a project whose root directory doesn't exist yet -
  optional starting structure, not mandatory (delete what you don't need); never touches an
  existing project's layout.
- `ccst pdata verify` now checks `.pdata-migrated/` archive evidence independently of the
  migration manifest, so a project that was migrated via `ccst pdata init` and later lost its
  manifest is flagged (FAIL, with recovery pointers to `ccst pdata schema show`/`schema list`)
  instead of being silently indistinguishable from a project that was never migrated.
- Two more `pm-*` skills - `pm-pdata-audit` and `pm-pdata-migrate` - are now bundled and
  installed by `ccst skills install`/`install-everything`, alongside the rest of the family.

### Changed

- The pdata migration-manifest file is renamed from `.ccst-pdata-proposal.json` to
  `.pdata-migration-manifest.json`, reflecting that it is permanent tool state, not a draft. A
  project migrated before this rename keeps working unchanged - every reader/writer now resolves
  the manifest through a single function that falls back to the legacy filename when present.

## [2.13.0] - 2026-09-04

### Added

- `created_at`/`updated_at` audit columns across every table in the five common stores
  (`ccmsg.db`, `ccsched.db`, `sessions.db`, `telemetry.db`, `command-cache.db`) that lacked them,
  backfilled automatically on connect for already-initialised installs. Where a table's existing
  column (`installed_at`, `last_reconciled_at`, `muted_at`) turned out to be last-write rather
  than first-write, it keeps its existing meaning and gains a real `created_at` alongside it;
  where an existing column (`registered_at`, `discovered_at`) was already immutable, no
  redundant column was added.
- A shared compare-and-swap primitive (`lib/db.py:cas_update`, extracted from `lib/pdata`'s
  proven pattern) and its first real use: `ccsched edit` no longer silently loses a concurrent
  edit to the same job — two `ccsched edit` invocations racing against the same job now have the
  second, stale-versioned write rejected (`JobVersionConflictError`) instead of silently
  overwriting the first.
- `ccmsg`, `ccsched`, and `sessions` each record an explicit, durable migration-completion marker
  (matching `telemetry.db`'s existing marker), recorded only after each migration's own
  verification step passes.
- The bundled CLAUDE.md fragment's `TaskCreate`/`TaskList`/`TaskGet`/`TaskUpdate` documentation
  and `ccd` auto-trust behavior (already shipped in 2.12.5) gained regression coverage for a
  simulated fresh-install (non-editable) package layout, formally closing out a previously
  reported packaging bug that code inspection showed was already fixed.

### Changed

- The `cccs_hooks` package (inherited from before these hooks moved into this repo from
  `claude-code-config-sync`) is renamed to `hooks`, matching how `lib/hook_registry.py` already
  refers to them. Pure rename — hook names, invocation syntax (`ccst hooks run <name>`), and all
  observable behavior are unchanged.

### Fixed

- `ccst doctor`'s pending-migration check no longer infers "already migrated" from row counts for
  `ccmsg`/`ccsched`/`sessions` — each of these stores' writers begin inserting rows the moment
  CCST is installed, well before any migration runs, so a machine that opened one session before
  migrating was silently downgraded from FAIL to WARN and the operator was never told the import
  was still outstanding. All four stores (including `telemetry`, unchanged in behavior) now read
  an explicit completion marker instead.

## [2.12.5] - 2026-09-04

### Added

- `ccd` now auto-trusts (via `--add-dir`) every project directory under a configured session
  root (`CLAUDE_SESSION_TOOLS_REPO_ROOT` / `CLAUDE_SESSION_TOOLS_PROJ_ROOT`), instead of
  requiring each one listed individually in `settings.json`'s `additionalDirectories` (which
  has no glob support). An unconfigured or invalid roots setup degrades to no extra trust rather
  than crashing `ccd`.
- The CCST-managed CLAUDE.md block now documents `TaskCreate`/`TaskList`/`TaskGet`/`TaskUpdate`
  as genuine cross-session task tracking (scoped by `CLAUDE_CODE_TASK_LIST_ID`, which `ccd`/`ccr`
  set from the project directory name), in the same style as the existing "Inter-session
  messaging" section - sessions were routinely telling users task tracking beyond the current
  conversation wasn't possible, having never discovered these deferred tools.

### Changed

- **`ccst doctor`'s `ENV:CLAUDE_SESSION_TOOLS_REPO_ROOT` / `ENV:CLAUDE_SESSION_TOOLS_PROJ_ROOT`
  checks now tell you exactly how to fix a WARN or FAIL**, including the
  `export` line to add and the file to add it to (`~/.shellrc.d/env.sh`, not
  `~/.shellrc.d/ccl.sh` — that fragment is fully rewritten on every `ccst
  shell install --apply` and silently drops hand-edits). The OK case is
  unchanged: just the resolved path.

### Fixed

- The `~/.claude/projects/<encoded-cwd>/` directory-name encoding is now computed by a single
  shared implementation everywhere it's needed. Two of the three previous, independent copies
  (`cccs_hooks/transcript.py`'s transcript-lookup helper, and `lib/rules.py::encode_cwd()` used
  by the `move-session` skill) were missing the `.`→`-` replacement Claude Code itself performs
  alongside `/`→`-`, so any cwd or username containing a dot broke transcript lookup and
  `move-session`. Both now delegate to the one corrected implementation.

## [2.12.4] - 2026-09-04

### Changed

- `ccst pdata verify`'s retained-run cap (`pdata_verify_runs` history) raised from 30 to 100,
  giving headroom for several laptops writing verify runs concurrently without evicting recent
  history.

### Fixed

- `ccst pdata resolve` no longer leaves a genuine vector-clock fork permanently stuck when both
  machines' record content happens to be identical (e.g. two machines independently re-deriving
  the same auto-reconciled data after diverging) - there is nothing for a human to choose between
  in that case, but `apply_resolution({})` used to reject an empty `choices` unconditionally, so
  `dump`/`rehydrate` would refuse forever with only `--force` (a blunt overwrite) able to unblock
  it. `apply_resolution` now only requires at least one choice when the diff actually has records
  to resolve; `ccst pdata resolve`'s diagnose mode (with no `--choice`) detects this specific case
  - a real fork, but a content-empty diff - and closes it automatically, reporting "clean (fork
  auto-closed)" rather than leaving it open behind a plain "clean" that gave no indication
  `dump`/`rehydrate` were still blocked. An ordinary already-in-sync project (no fork) is
  unaffected - diagnose mode stays fully side-effect-free for that, the overwhelmingly common,
  case. Found and reproduced live during a manual fork-testing walkthrough
  (multi-laptop pdata sync design doc).

## [2.12.3] - 2026-08-31

### Added

- `ccst ccsched-jobs install`'s "changed (not touched)" line and `ccst doctor`'s per-job
  `ccsched-job:<id>` check now show the actual per-field before/after values for a bundled job
  that has drifted from its shipped definition, not just the names of the fields that differ -
  e.g. `command:` / `- bundled: ...` / `+ current: ...`, one block per differing field. `command`
  renders as an actual shell line (`shlex.join`), not a Python tuple repr. `ccst doctor` also loses
  its "run install --apply to see the diff" indirection since the diff is now inline.

### Changed

- The SessionStart/UserPromptSubmit scheduled-task catch-up digest now coalesces a job's repeated
  clean-output runs (e.g. `pdata-sync-hourly` ticking more than once before the next session)
  into one line carrying a count and the span covered, showing only the most recent run's output -
  instead of one full output block per run. Findings (a nonzero-exit run reporting something) are
  unaffected - still always shown individually, same as before.

## [2.12.2] - 2026-08-31

### Added

- `ccsched rename <old-id> <new-id>` renames a job's id in place. Its run state
  (`last_success`, `consecutive_failures`, `suspended`, ...) and its ledger history
  (`ccsched status`) carry over to the new id - older runs stay retrievable under the new name
  rather than being orphaned under the old one. Refuses while the job is currently running, so a
  rename can never race an in-flight run's lock file or state row.

### Fixed

- `ccd` and `ccr` now set `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` alongside `CLAUDE_CODE_TASK_LIST_ID`
  in the launched session's environment. Claude Code >=2.1.233 hides the TodoWrite/TaskCreate/
  TaskGet/TaskUpdate/TaskList tools by default on Opus 4.8, Sonnet 5, Fable 5, Mythos 5 and later
  unless this is set, so every `ccd`/`ccr`-launched session on those models was running without a
  task list even though the per-project `CLAUDE_CODE_TASK_LIST_ID` machinery was already wired up.
- The `pdata-sync` `SessionEnd` hook no longer fails every session exit with a Claude Code hook
  JSON validation error. It emitted a `hookSpecificOutput` block on every event, but Claude Code's
  hook output schema has no `hookSpecificOutput` shape for `SessionEnd` at all - the discriminated
  union simply doesn't define one, confirmed by inspecting the installed Claude Code binary's own
  schema (`SessionStart`, `Stop`, and a dozen other events each have one; `SessionEnd` has none).
  `on_session_end` never had a message to show anyway, so the field is now omitted entirely for
  that event. Found live: reported on both WSL2 and macOS.
- `ccst hooks run pdata-sync`'s `SessionStart` occupancy gate no longer treats every session's own
  just-started project as "occupied by another session". It excluded `os.getppid()` from the
  occupancy check, but a hook's `command` runs via `/bin/sh -c "<command>"`, and on any system
  where `/bin/sh` is dash rather than bash - the Debian/Ubuntu/WSL2 default - dash does not replace
  itself with the command it's running the way bash does for a single simple `-c` script. That
  leaves a real `sh` process between `claude` and the hook, confirmed empirically (not assumed) by
  installing a diagnostic `SessionStart` hook in a scratch project and walking `/proc/<pid>` for
  the whole ancestor chain. `os.getppid()` therefore resolved to the `sh` wrapper - a PID that
  never appears in the occupancy check's `pgrep -x claude` results - so the exclusion silently
  matched nothing, and the automatic cross-machine rehydrate at session start effectively never
  fired. A new `occupancy.launching_claude_pid` walks up the process tree to the nearest ancestor
  actually named `claude` before excluding it. Found live: a manual `ccst pdata rehydrate` picked
  up a change the automatic `SessionStart` hook had silently skipped every time.
- `ccst hooks run pdata-sync`'s `SessionStart` outcome is now always visible as a `systemMessage` -
  including the common "nothing to sync" and "another session has this project open" cases, which
  were previously silent by design. The silence made it impossible to tell, from inside a session,
  whether the hook had run at all.
- `ccsched status <job>` now prints the ledger's captured diagnostic text under each row when
  present, instead of silently dropping it. The `error` column was already being written on every
  run/fail event - diagnosing a scheduled-job failure previously meant going around the CLI to
  query `telemetry.db`'s `catchup_events` table directly.
- The scheduler's crash-path capture (`worker.classify_outcome`) now falls back to stdout's tail
  when a crashed run's stderr is empty, instead of recording no detail at all. A controlled
  `sys.exit(1)` after a clean, expected-shape failure - e.g. `ccst pdata verify`'s "ISSUES in N of
  M project(s)" summary - prints its diagnostic to stdout, not stderr; the ledger's `error` field
  was silently `null` for exactly that kind of failure, the one case where the tool actually did
  explain itself.
- `ccst pdata verify --all-projects` no longer lets one project's unexpected exception (a corrupt
  `.db`, a transient race with a concurrent writer, a genuine bug) silently abort the rest of the
  sweep - previously only the expected "no data store found" `ValueError` was caught, so anything
  else propagated uncaught and no later project in the sweep was checked at all, with no ledger
  detail to show why. Any other exception is now caught, reported to stderr, and followed by
  exactly one automatic `--full` diagnostic rerun of that project - never chained further even if
  the rerun crashes too, so a persistently broken project reports once and the sweep moves on
  rather than retrying in a loop. Found live: a `pdata-verify-all` scheduled run crashed silently
  on one project with an empty ledger `error` field and no other project's result visible from
  that run's telemetry.

## [2.12.1] - 2026-08-30

### Fixed

- `ccst pdata init --project NAME` (no `--write`) now reports a pending adopt-from-dump directly
  instead of running an ordinary classification pass, when a published sync dump already exists
  and this machine has no local pdata content for the project yet.
- Fixed a real bug found live during manual cross-laptop verification: a dry run's own
  `repository.connect()` call created an empty, persistent local `.db` as a side effect, which
  `_adopt_from_dump`'s file-existence check then misread as "already migrated here" - silently
  skipping adoption on a `--write` run and falling through to classify/import instead. A second,
  compounding bug meant a failed `--write`'s soft-deleted rollback rows were also misread as real
  content. `repository.has_any_records()` now checks for a live (non-soft-deleted) row, shared by
  both the dry-run report and `_adopt_from_dump` itself, so neither an incidental empty file nor a
  rolled-back attempt's tombstones can block a genuine adoption again.

## [2.12.0] - 2026-08-30

### Added

- **Multi-laptop `ccst pdata` sync.** A `pdata`-migrated project's `.db` now stays in sync across
  machines via `.pdata-db-dump/latest.sql`, published to (and read from) the project's own
  OneDrive-synced folder — no server, no new dependency, machine-local per §-storage-layout intact.
  - **Vector clock** (`lib/pdata/vector_clock.py`, `vector_clock_store.py`): a `pdata_meta` table
    tracks each known machine's revision count; every local write bumps this machine's own entry
    in the same transaction as the data change.
  - **Machine identity** (`lib/machine_identity.py`, `ccst machine-identity show|confirm`):
    `CCST_MACHINE_NAME` env override, else a confirmed on-disk name, else the raw hostname
    (unconfirmed) — with a same-project collision check so two machines can never silently share
    one identity.
  - **Deterministic dump format** (`lib/pdata/dump.py`): explicit `ORDER BY` per table's primary
    key rather than raw `sqlite3.iterdump()`, which was empirically confirmed non-deterministic
    for a composite-PK table across two logically-identical DBs with different edit histories.
    Header carries `machine_id`/`dumped_at`/the full vector; a sha256 checksum guards against a
    half-written publish (crash, or an interrupted OneDrive sync).
  - **Atomic rehydrate** (`lib/pdata/rehydrate.py`): a non-blocking exclusive lock check
    immediately before the swap, then a temp-file-plus-`os.replace()` atomic swap over the live
    `.db` — never a partial/torn write.
  - **Process safety** (`lib/occupancy.py`): SessionStart and the hourly job never rehydrate a
    project while a live `claude` process (this machine or otherwise) is already working in it —
    `pgrep`/`/proc/<pid>/cwd` on Linux, `lsof -Fn` on macOS, failing safe (occupied) on any error.
  - **Adopt-from-dump** (`lib/pdata/init_service.py`): `ccst pdata init` on a second machine, given
    an existing published dump for that project, rehydrates from it directly instead of running
    classification/import — the second machine's first-ever setup is just a fast-forward.
  - **Cross-machine conflict resolution** (`lib/pdata/resolve.py`, `ccst pdata resolve`):
    relational-integrity-safe (a base row and its extension row always resolve together),
    all-or-nothing per call, with dedicated non-choosable categories for an id collision, a
    group-rename ambiguity, a delete-vs-update conflict, and a schema-catalog-only fork — none of
    which a blunt `local`/`dump` pick could resolve without silently discarding real data.
  - **CLI**: `ccst pdata dump|rehydrate|resolve [--project NAME | --all-projects] [--force]`, and
    `ccst pdata sync-check [--project NAME | --all-projects]` — the automatic-trigger algorithm
    (rehydrate-check, then a dump-check that skips a genuinely-unchanged republish) shared by the
    hourly job.
  - **Notification** (`lib/pdata/sync_notify.py`): a genuine conflict (fork or checksum failure)
    goes to Telegram and the existing SessionStart catch-up digest, on every trigger that can hit
    one — SessionStart, SessionEnd, the hourly job, and a manual `dump`/`rehydrate` without
    `--force`. Ordinary reads/writes on an affected project keep working throughout, with a
    warning banner, never a hard block.
  - **Automatic triggers**: `cccs_hooks.pdata_sync` (`ccst hooks run pdata-sync`) wires the above
    into `SessionStart` (rehydrate-check) and `SessionEnd` (dump-check), and a new bundled
    `pdata-sync-hourly` `ccsched` job (`every:1h`, defined but not auto-provisioned — run
    `ccst ccsched-jobs install` to adopt it) covers the case where no session is open.
  - `pm-pdata-conflict-resolution` skill extended with a "Cross-machine fork" section alongside
    its existing single-record optimistic-concurrency guidance — one skill, one protocol,
    regardless of which of the two mechanisms caught the conflict.

## [2.11.2] - 2026-08-29

### Fixed

- `pm-update-central-files`'s session-output AUTO item (per-session registration of `out/`
  deliverables, the primary path - `reconcile-session-output`, fixed in 2.11.1, is only the
  7-day backfill) now skips entirely for a project outside `$CLAUDE_SESSION_TOOLS_PROJ_ROOT`,
  instead of registering session output for any `~/repos/*` dev repo it happened to run in. Reuses
  2.11.1's fix directly - the schema-only bootstrap step it already ran first now legitimately
  fails for an out-of-scope project, and the skill stops there rather than proceeding. Applies
  whether the skill runs mid-session or at session end - the check is about where the project
  lives, not when in the session it's applied.

## [2.11.1] - 2026-08-29

### Fixed

- `ccst pdata reconcile-session-output` (and `ccst pdata verify`'s underlying project discovery)
  no longer treats `~/repos/*` dev repos as projects. `discover_projects_with_sessions()` scanned
  both `$CLAUDE_SESSION_TOOLS_REPO_ROOT` and `$CLAUDE_SESSION_TOOLS_PROJ_ROOT`, so any dev repo
  with its own `cc-sessions/` history (Claude Code run directly inside it) silently grew a
  `project-db/<name>.db` purely for the session-output index — 19 such repos had one on
  inspection. Scoped to `$CLAUDE_SESSION_TOOLS_PROJ_ROOT` only via a new
  `roots.require_proj_root()`; `$CLAUDE_SESSION_TOOLS_REPO_ROOT` is no longer consulted by this
  feature at all (it's still used, unchanged, by everything else that calls
  `load_session_roots()` — session-tag rules, `ccr`/`ccd`/`ccs`, messaging, move-session).

### Added

- `ccst gc prune` — the execute half of `ccst gc report`, which has been report-only since it
  shipped. Deletes the same orphaned per-session-uuid entries `gc report` identifies (same
  orphan definition, reused unchanged), gated by an explicit `--execute` flag (default: dry
  run) and a `--min-age-hours` floor (default 24) so a brand-new session's own
  scheduler/messaging state is never deleted out from under it before its transcript exists.
  Two of the five stores (`scheduler-cursors`, `messages-cursors`) have no timestamp column of
  their own — the floor is computed once per uuid from the three stores that do, and a uuid
  with no age evidence anywhere is reported as `skipped (age-unknown)`, never deleted regardless
  of the floor. `--only STORE` (repeatable) restricts to a subset of the five stores. `ccst gc
  report`'s output now suggests running `ccst gc prune` whenever it finds orphans.

## [2.11.0] - 2026-08-27

### Added

- **Scheduled jobs are now a bundled, installable CCST component, on equal footing with skills
  and hooks.** `ccst ccsched-jobs install` (dry run by default, `--apply` to register) is one of
  `install-everything`'s five steps, so all eight bundled jobs below get registered automatically
  on every fresh install and on every version upgrade, exactly like the bundled skills/hooks
  already do - no separate manual `ccsched add` step required. See the README's new "Bundled
  scheduled jobs" section for the full list and behaviour.
- Six new bundled `ccsched` jobs: `ccst-doctor-drift-weekly` (`ccst doctor --drift`),
  `session-gc-report-weekly` (`ccst gc report`), `update-command-cache-reminder`,
  `telemetry-trim-weekly` (`ccst telemetry trim`), `ccsched-no-op-demoing-job-visibility`
  (confirms the scheduled-job notification pipeline is reaching Telegram and the SessionStart
  digest), and `clean-hook-sessions-weekly` (weekly unattended run of the new
  `clean-hook-sessions` skill's script) - alongside the two already bundled
  (`pm-session-output-reconcile`, `pdata-verify-all`), for eight total.
- New `clean-hook-sessions` skill (moved in from the personal `claude-code-config-sync` repo,
  relicensed from "personal use only" to this repo's MIT license): archives (tar.gz, verified)
  then deletes `bash-security-review`'s own hook-security-check session transcripts, which
  otherwise pile up by the thousands and pollute `claude --resume`/`--continue`. Its bundled
  `clean-hook-sessions-weekly` job resolves the script path from `Path.home()` at import time
  (never a literal machine path in source), matching wherever `ccst skills install` symlinks it.
- Three bundled definitions adopted live tweaks made by hand ahead of this release, found by
  diffing every bundled job's source against `ccsched show <id>`: `telemetry trim --max-size`
  raised from 10 to 50 (10 MB trimmed too aggressively in practice); `clean-hook-sessions-weekly`'s
  cadence anchored (`every:7d@from=2026-08-28`) instead of plain `every:7d`, for drift-free
  weekly scheduling; and `pdata-verify-all`'s `surface` flipped from `False` to `True` (a
  completed run always surfaces its result either way - the flag only gates the "launched,
  running in background" notice at start, which turned out to be worth seeing for this job).
- `ccst ccsched-jobs install` and `ccst doctor` now detect when an already-registered bundled job
  has drifted from its shipped definition - hand-edited via `ccsched edit`, or disabled via
  `ccsched disable` - and report it as `changed (not touched)` / `disabled (not touched)` instead
  of silently counting it as `already registered`. Neither state is ever auto-corrected; the
  install-time report tells you what to run (`ccsched edit`/`ccsched enable`) if you want to
  realign, or that your customization was left alone. `lib/scheduler/bundled_jobs.diff_from_bundled`
  is the single comparison both call sites use, deliberately ignoring `enabled` (that's per-machine
  operational state, not part of a bundled definition).
- `ccst ccsched-jobs install` now also tells a bundled job you deliberately removed with
  `ccsched remove` apart from one this machine has simply never installed - the former is
  reported as `deleted (not re-added)` and never silently re-registered on the next version
  bump. A new `ccsched.db` table (`bundled_job_installs`) records every bundled job ever
  installed on this machine, since `ccsched remove` itself leaves no trace to check against.
  `--reinstall JOB_ID` (repeatable) is the explicit override that brings a deleted one back.
- `bash_hard_deny.py` now hard-blocks two more categories: `git branch` force-delete (`-D`,
  or `-d`/`--delete` combined with `-f`/`--force`, any order, including combined short flags
  like `-Df`/`-fd` - plain `git branch -d`, which git itself refuses on unmerged work, is
  unaffected) and `git push` branch deletion (`--delete`/`-d`, or the `:<branch>` empty-refspec
  form). Both require the user to run the command themselves in their own terminal, matching
  the existing `sudo`/`gh release delete` precedent - not an 8-digit-confirmable action, since
  `confirm_8digit.py` currently gates by exact MCP tool name only, not Bash-command pattern.

### Documentation

- README's "Bundled hooks" table gains the missing `bash-hard-deny` row (categorical Bash
  hard-deny gate) - every other PreToolUse Bash hook already had one.

## [2.10.1] - 2026-08-27

### Changed

- `ccsched add`/`edit --help` now documents every option in full - cadence syntax, coalesce
  modes, catchup-window/timeout formats, and what a non-zero success exit code means - instead
  of leaving most flags with no help text at all. The two subcommands validate the same fields
  via `jobspec.validate_job_fields`, so their help strings are built from one shared set of
  constants rather than duplicated (and liable to drift) per subcommand. `ccsched show`'s
  per-job field printer is factored out into `_print_job` and reused by `ccsched edit`, so a
  successful edit now prints the job's resulting full spec instead of just an "updated <id>"
  confirmation.

## [2.10.0] - 2026-08-25

### Added

- `ccst pdata verify --all-projects` gains `--verbose`. Without it, `--all-projects` now
  prints one summary line - a clean confirmation, or an "ISSUES in N of M project(s)"
  flag naming `--verbose` for detail - instead of a line per project even when every one
  is clean. This was the "very long" default output the scheduled `pdata-verify-all` job
  printed into every catch-up digest; `--project` (already just one project's worth) and
  `--all-projects --verbose` are unaffected, still full per-project detail.

### Fixed

- **A `claude -p` sub-session spawned by `bash_security_review.py` to review one Bash
  command no longer reconciles or surfaces scheduled jobs at all.** Every risky Bash
  command fired its own SessionStart hook in a headless sub-session nobody ever reads the
  catch-up digest of - the dominant source of throwaway reconcile-throttle/cursor rows.
  `catchup.py` now short-circuits on the `CLD_SESSION_MODE=hook` env var those
  sub-sessions already carry, before touching the ledger or registry.
- **The catch-up digest now reads chronologically, coalesces repeated same-job lines, and
  surfaces `BACKFILL` output.** `surface()` previously built its report list in two
  disconnected passes - FAIL/RUN-with-output/BACKFILL/SUSPEND in ledger order, every bare
  LAUNCH/RUN deferred to a block appended after - so a digest mixing event types never
  actually read in the order things happened; every report now carries a sort timestamp
  and the full list sorts once before return. A job reconciled by several short-lived
  sessions within one sweep (e.g. the bash-security-review sub-sessions above, before
  their own fix landed) replayed as N near-identical "ran"/"launched" lines; same-job/
  same-kind entries below the existing summary-fold threshold now coalesce into one line
  carrying a "×N (most recently ...)" count. `BACKFILL` (>1 missed interval caught up in
  one attempt) never read the ledger's captured stdout, only plain `RUN` did, despite
  `worker.py` capturing it identically for both - `BACKFILL` now shares `RUN`'s
  output/findings handling. Every `RAN`/`LAUNCHED` line also carries a relative-age suffix
  when known, so a result read back from an earlier run is never mistaken for something
  that just happened next to a fresh launch of the same job.

## [2.9.0] - 2026-08-25

### Added

- New `ccst pdata rename-group --project NAME --from OLD --to NEW [--write]` command - renames
  a record_group's `records` rows, its `record_group_fields` rows, and its `ext_<group>` table
  in one transaction, backing up the project first (dry-run by default, same shape as
  `ccst pdata reorganize`). Also updates every matching entry in `.ccst-pdata-proposal.json`
  when the project has one - skipping that step is what previously made a hand-renamed group
  fail `ccst pdata verify`'s row-count-parity check forever with a false "possible data loss"
  (the check cross-references live row counts against the manifest's archived-file entries by
  record_group name). Refuses to rename onto a `--to` name that already has rows or an
  extension table, rather than silently merging into it.

### Fixed

- **`ccsched` now pushes a Telegram notification for every job outcome, not just
  auto-suspend.** `lib/scheduler/notify.py` gained `push_outcome()`, wired into
  `worker.py`'s `_run_body` at the same points it already records RUN/FAIL ledger
  events. Fires for every FAILED and RAN (BACKFILL folds into RAN) outcome -
  `JobSpec.surface` no longer gates push or the in-session digest for a completed run
  at all; only the transient LAUNCHED "started" notice still respects it. A run's
  captured stdout is also no longer discarded on a clean (0-exit) exit - previously
  only a nonzero "found something" exit's stdout was captured; now both are, rendered
  with distinct wording in the digest (`✓ ran X:` neutral vs `⚠ X ran with findings:`
  warning, always exactly one line-group per run) so a passing verify-style job's
  confirmation output is visible instead of silently thrown away.
- **SessionStart's catch-up digest now looks back 24h**, not just since the session's
  own seeded cursor. Previously a job that ran and completed between sessions - with
  no live session open to catch it via a later UserPromptSubmit digest - was lost
  forever, since every new session's cursor seeds at "now" (§9.3). `surface.surface()`
  gained a `lookback` parameter (SessionStart only; UserPromptSubmit is unchanged) and
  `ledger.py` gained `offset_before_ts()` to compute the widened starting offset via a
  single indexed query rather than loading the whole ledger table.
- **`ccsched run <id>` (the manual CLI trigger) now matches the real scheduled worker's
  push and capture behaviour.** It was a separate, hand-maintained implementation from
  `worker.py::run_job` that never got the two fixes above - it still only captured
  stdout on a nonzero exit, and never pushed to Telegram at all. Extracted the shared
  classification/capture/push logic into `worker.classify_outcome()`, called by both
  `_cmd_run` and `_run_body`, so the two entry points can no longer drift apart the way
  this gap happened in the first place.
- **`ccst pdata init --write` now refuses immediately if another process already holds
  the project's `.db` open**, via a non-blocking `BEGIN IMMEDIATE` pre-flight probe
  before any mutation begins. Previously the only protection was a passive 5-second
  busy-timeout, which only failed *after* `--write` had already started mutating
  things. No-op for a project's first-ever `--write` (no pre-existing `.db` to guard).
- **A failed job's captured diagnostic text now comes from the tail of stderr, not the
  head**, with a larger budget (200 → 500 characters). For a Python traceback, the
  exception type and message that actually explain the failure sit on the *last* line -
  the previous head-truncated capture almost always kept only the "Traceback (most
  recent call last): File ..., line ..." header and discarded the part a person would
  need to diagnose the failure.
- Test suite hardened against ever reaching the real Telegram API: an autouse fixture
  in `tests/conftest.py` deletes `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` and points
  `CCCS_CREDS_PATH` at a path that cannot exist, so `notify._credentials()` always
  returns `None` regardless of whether any individual test remembers to stub the
  poster itself. (Prompted by several pre-existing `test_worker.py` cases that called
  `wk.run_job(...)` without stubbing `notify_push`, which - on a dev machine with real
  credentials configured - sent real push messages on every `pytest` run.)

## [2.8.2] - 2026-08-22

### Fixed

- `ccst pdata init`'s two migration-prompt reminders (dry-run's doc-update prompt, `--write`'s
  doc-update and skills-update prompts) now say to run the prompt in a fresh Claude Code session
  started in the project directory, not just print its path. Each prompt's own Step 1 aborts if
  cwd isn't the project root, so a bare path with no such instruction invited running it inline
  in whatever session called `ccst pdata init` instead.
- `ccst pdata add`/`ccst pdata update --field name=null` now sets the column to real SQL `NULL`
  instead of silently storing the four-character string `"null"`. A consuming skill's
  SKILL.md already documented `--field next_due=null` as the way to clear a
  field, so the CLI now actually honours it.

### Documentation

- `pm-pdata-schema-design` SKILL.md now documents that `ccst pdata update`'s `--content` and
  `--field` writes are independent and never auto-synced - a record group whose `content` is
  designed to mirror its fields must have every caller pass a matching `--content` on each
  `--field` update itself. (Investigated as a suspected divergence bug; the divergence is the
  tool's actual, deliberate contract, not a defect - see `update_record`'s docstring in
  `lib/pdata/service.py`.)

## [2.8.1] - 2026-08-21

### Added

- New `ccst pdata reorganize --project <name> --folder <folder> --strategy
  by-year|by-year-month [--write]` command - splits a flat folder into a nested (by-year or
  by-year/month) structure, keeping any matching pdata records' `file_path` correct and backing
  up the project first (dry-run by default, same shape as `ccst pdata init`). Scoped to exactly
  that one operation - deciding *when* a folder needs splitting stays a documented, advisory
  judgement call, not something ccst detects or enforces automatically.
- New `pm-project-layout-reference` skill - the canonical reference for `~/cc/<project>`'s
  optional folder conventions (`correspondence/`, `meetings-and-calls/`, `analysis/`,
  `workstreams/`, `workstreams-archived/`), the assessment criteria for using them (the 500-file
  threshold that triggers `ccst pdata reorganize`), and how a workstream moves from active to
  archived.
- The two `ccst pdata init` migration prompts (`pdata-migration-claude-md-update.md`,
  `pdata-migration-skills-update.md`) now have real, step-by-step content instead of
  placeholders.

## [2.8.0] - 2026-08-20

### Added

- `ccst pdata init` now ships two reusable prompts alongside it, bundled the same way `skills/`
  is - `pdata-migration-claude-md-update.md` and `pdata-migration-skills-update.md` - for
  finding and updating a project's own docs and Claude Code skills that still reference the
  pre-migration flat-file layout after a `--write`. Dry-run prints the doc-update prompt's path;
  a successful `--write` prints both. **The two prompts currently ship as placeholders** - their
  real step-by-step content is gated on a design conversation about `~/cc/<project>` scaffolding
  conventions (see `docs/superpowers/specs/2026-08-20-pdata-migration-prompts-design.md`).

## [2.7.2] - 2026-08-20

### Fixed

- **`ccst pdata init --write`**'s log file now ends in an unambiguous `SUCCESS` or
  `ERROR: ...` line on every exit path, including an exception that escapes unhandled - a log's
  *absence* of a success line is now itself the signal something went wrong, not something that
  has to be inferred from what's missing at the end of the file.

### Changed

- **`ccst pdata init --write`** now prints `ccst pdata verify --project <name> --full` after a
  successful run, so the self-verify command doesn't need to be already known or remembered -
  existing output, no new flag.
- Pre-cutover backup archives are now named `<project>-<YYYYMMDD-HHMMSS>.tar.gz` instead of
  `<project>-<epoch>.tar.gz` - human-readable at a glance, with the same second-granularity
  collision-resistance the epoch format had.

## [2.7.1] - 2026-08-20

### Fixed

- **`ccst pdata init --write`**'s backup-retry backoff is no longer a fixed-length lookup
  tuple indexed by attempt number, which would have silently broken with an `IndexError` if
  the retry-count constant were ever changed without a matching edit elsewhere. Backoff is
  now a formula keyed only off the attempt number.
- Each failed backup attempt is now reported through `--write`'s progress stream and log file
  before its retry, instead of only the final outcome (success or a single failure message)
  being visible.

### Changed

- The `.db` snapshot inside `--write`'s pre-cutover backup archive now shares its
  WAL-safe-copy implementation with the existing `lib/db.py` `backup_to()` helper (previously
  duplicated) - a correctness improvement that also applies to `ccst repair-sessions`'s own
  backup step, which no longer takes any connection on the live store it's backing up.

## [2.7.0] - 2026-08-20

### Fixed

- **`ccst pdata init --write`** no longer crashes with a raw traceback if its pre-cutover
  backup step hits an I/O error (e.g. a transient failure reading a network- or
  DrvFS-backed project root) or a locked/errored `.db` file. The failure is now retried a
  bounded number of times, and if it still fails, every row inserted during that run is
  rolled back and reported as a structured failure - matching the existing
  verification-failure behaviour - instead of leaving a half-completed migration (DB rows
  committed, cutover never run) with no non-crash signal.
- The backup tar.gz is now written to a temp path and atomically renamed to its final name
  only on full success, so an interrupted backup can never leave a corrupt file sitting at
  the filename a valid backup would use.

### Added

- **`ccst pdata init --write`** now backs up the project's `.db` (via the sqlite3 backup API,
  for a point-in-time consistent snapshot even under WAL mode) alongside the existing
  `project_root` tar, inside the same archive, before cutover touches anything.
- **`ccst pdata init --write`** streams phase-by-phase progress to stdout (import / verify /
  backup / cutover, including on failure/rollback) instead of producing no output until it
  finishes or crashes, and writes everything printed - plus the traceback of anything that
  still escapes unhandled - to a new `ccst-pdata-init-write.log` file inside the project,
  flushed after every line.

- **`ccst hooks run pending-rename`** — the move-session skill's SessionStart marker check is now
  registered through CCST's own `config/hooks-bundle.json` (timeout 10s) instead of by hand in
  `claude-code-config-sync`'s settings.json, so CCST owns every hook it ships.

### Fixed

- **The pending-rename SessionStart hook no longer dies silently on a slow filesystem.** It
  canonicalises its scan root once (`cd -P`), so a project reached through a symlink — e.g.
  `~/cc/<project>` pointing at a 9p-mounted Windows drive — is walked by its real path, and it
  enforces its own 5s soft deadline (`CCST_PENDING_RENAME_SOFT_TIMEOUT`) inside a 10s registered
  timeout. Overrunning now prints a short notice plus the manual command; previously the harness
  killed the hook with zero output, losing the entire remediation block. The registered timeout is
  10s rather than the 7s a 5s deadline would suggest because a wait of any kind can return ~2.9s
  late when the hypervisor parks an idle vCPU - measured at 3/20 runs for `sleep 5`, `read -t 5`
  and a pure busy-loop alike. The deadline waits in re-armed 1s slices, which cut that to 1/46
  runs; the registered timeout covers the residue (deadline + one whole slack event + emit time).
- **Stale pending-rename markers no longer nag.** A marker whose `/rename` has already been applied
  (the session transcript's `custom-title` equals the marker's `tag`) is left out of the report;
  the marker file itself is untouched, since deleting files stays a user action. Above three
  genuinely pending markers the per-marker dump collapses to a count plus the two bulk-clear
  commands.

## [2.6.0] - 2026-08-18

### Added

- **`ccst hooks run context-window-warning`** and **`ccst context-override [on|off|status]`** —
  the context-window Stop-hook nudge and its override skill, previously owned by
  `claude-code-config-sync`, now live natively in CCST with identical behaviour (same 150k/200k
  thresholds, same message wording). The override flag moved from a
  `~/.claude/context-overrides/<session_id>` file to a `context_overrides` row in the shared
  `sessions.db`.

## [2.5.0] - 2026-08-17

### Changed

- **`ccst` now syncs its own install config automatically instead of nudging you to.** After an
  upgrade, the next non-exempt `ccst` command runs `install-everything --apply` itself, prints two
  lines to stderr saying it did, and then runs the command you asked for. 2.4.0's nudge-and-block
  gate is gone: it was guarded by `sys.stderr.isatty()`, and neither Claude Code's Bash tool nor a
  scheduled `ccsched` job has a TTY, so it never fired for the automated workflows that motivated
  it — and a nudge was the wrong remedy anyway, since what goes stale on an upgrade is
  *registration* (a new hook isn't in `settings.json` until `install-everything` runs) and that is
  one idempotent command the tool can run itself. `is_interactive` no longer gates anything
  anywhere.
- The auto-sync never writes to stdout and never changes the invocation's exit code. `--json`
  output stays machine-readable, and `ccsched`'s failure ledger can't mistake an install problem
  for a job failure.
- **`ccst doctor`'s `install:synced` WARN** now says the config will be applied automatically on
  the next `ccst` command, rather than telling you to run it.
- `install-everything.sh` runs `ccst install-everything --apply` instead of four separate partial
  install commands (which also means it now registers the bundled scheduled jobs, which it was
  silently skipping). README's recommended flows do the same; the five partial `install`
  subcommands are unchanged and still documented, now marked as advanced use for custom
  `--target`/`--source`/`--hook` and single-category dry runs.

### Added

- **`CCST_NO_AUTO_SYNC=1`** disables the automatic sync entirely — for CI, for bisecting, and for
  any environment where `~/.claude` must not be touched.
- **Failure backoff.** A sync that fails does so persistently (a real `~/.claude/skills/<name>`
  directory where a symlink belongs, unbalanced `CLAUDE.md` sentinels), so the version, timestamp
  and rc are recorded and it backs off for six hours rather than reprinting a failing five-step
  install on every command. Installing a different version resets it. The record is cleared by any
  successful sync, including an explicit `ccst install-everything --apply`.
- **`ccst doctor` FAILs `install:synced`** when an automatic sync has already tried and failed for
  the installed version, naming the rc and timestamp. That state is not self-recoverable, which is
  this check's own WARN/FAIL criterion.
- An exclusive, try-once apply lock (`~/.local/share/claude/.install-sync.lock`) so a scheduled job
  and an interactive command can't apply concurrently. A contender skips rather than waiting — the
  winner is applying the same thing.

### Exempt from the automatic sync

`ccst hooks run <verb>` (fires on every tool call in every open session, and must not rewrite
`settings.json` mid-session from inside a hook Claude Code invoked from `settings.json`),
`install-everything`, `doctor`, `repair`, `migrate`, any `install`/`uninstall` verb, and anything
run with `CCST_NO_AUTO_SYNC=1`. Machines where nobody ever types a `ccst` command still self-heal
within ~24h via the bundled daily `pdata-verify-all` scheduled job.

## [2.4.0] - 2026-08-15

### Added

- **`ccst` now nudges an interactive user when `install-everything --apply` hasn't been run for
  the currently-installed version.** `uv tool install --reinstall`/`--upgrade` (and `pip`/`pipx`
  equivalents) don't run any code after installing, so nothing previously told a user their
  skills/hooks/shell functions/scheduled jobs/`CLAUDE.md` config might be out of sync with a new
  version — the exact gap that let stale `~/.claude/skills/*` symlinks survive a package
  relocation undetected. `ccst install-everything --apply` now records the version it last
  succeeded for (a new `install_sync` table in `sessions.db`); any interactive `ccst` invocation
  (a real TTY on stderr) on a different version prints a nudge and exits, pointing at `ccst
  install-everything --apply`. Automated callers are never affected: `ccst hooks run <verb>` (the
  path Claude Code invokes on every tool call in every open session), every scheduled `ccsched`
  job, and any future non-interactive caller are exempt by construction, since none of them have a
  TTY. `ccst install-everything`, `ccst doctor`, `ccst repair`, and `ccst migrate` are also always
  exempt, so a user always has a way to see or fix the state this nudge is protecting against, even
  when the marker's own store (`sessions.db`) is corrupt.
- **`ccst doctor` reports install-sync state as a check (`install:synced`).** WARN, not FAIL —
  always self-recoverable with one command, same severity as the existing `ccsched-job:*` checks.
- `uv run <trusted-verb>` (e.g. `uv run pytest`, `uv run python -m ...`) now gets the same
  zero-review trust as the bare verb. `uv sync`/`build`/`lock` are now recognised as write-risk and
  cached after one real review, matching `npm install`/`cargo build`.

### Changed

- **`ccst doctor` now prints only WARN/FAIL results by default**, with a hint pointing at the new
  `--all` flag to see the full check list. A clean machine's `ccst doctor` output was otherwise
  dozens of `[OK]` lines a user had to scroll past to find the one thing that needed attention.
  `ccst doctor --all` reproduces the previous, always-print-everything behaviour. `--drift` mode
  (already WARN/FAIL-only, plus mute-aware) is unaffected.

### Fixed

- **`ccst doctor`/`repair`/`install-everything`'s health check could traceback on a corrupt
  `sessions.db` instead of reporting it cleanly.** `sqlite3.connect()` opens lazily and only fails
  once a query actually touches the file, so `check_sessions_project_dir_absolute` (reached by
  both `ccst doctor` and `install-everything`'s trailing health check), `_cmd_repair_sessions`
  (both dry-run and its `--execute` backup step), and `doctor_mutes.load_mutes` (`--list-mutes`/
  `--drift`) all still tracebacked on a corrupt store even after the initial `record_synced()` fix
  — undermining the exact recovery path (`ccst repair sessions`) this release's install-sync
  nudge depends on. All four sites now catch the corruption and report it as a normal check
  result/CLI error instead of an unhandled exception. Add/remove-mute (the write path for
  `--mute`/`--unmute`) is intentionally not covered — a raw traceback there is a UX-quality gap,
  not a correctness one, since there's nothing to preserve on a definitely-corrupt file.
- **`bash-security-review` let short, unpiped, write-risk commands bypass review entirely.** A
  bare `rm -rf ...` (or any other write-risk command with no shell composition and under the
  120-character trivial-allowlist length threshold) previously fell through to Tier 0.5's
  read-only pre-filter unreviewed, because `has_write_risk()` was only consulted for commands with
  pipe/redirect composition or over the length threshold. It's now consulted for every command
  that reaches Tier 0.5, regardless of shell composition or length. Several `_HEURISTIC_PATTERNS`
  entries also matched inside unrelated longer words — `sync`/`rsync` inside `nc`, `somebase64`,
  `printenvironment`, `newwget` — forcing unnecessary reviews on harmless commands; those patterns
  are now word-boundaried. The `id_rsa`/`id_ed25519` credentials-path pattern also briefly grew a
  matching trailing `\b` in the same sweep intended to exclude `myid_rsa_backup.txt`-style false
  positives; that trailing boundary was removed again since it silently stopped matching the
  mainstream `id_rsa_<host>`/`id_ed25519_<purpose>` suffixed key-naming convention — a real
  coverage regression, not a false-positive fix (the leading `\b` alone already excluded the
  intended false positive).

## [2.3.0] - 2026-08-14

### Fixed

- **A `pip`/`uv tool install`-from-PyPI install couldn't find its own bundled skills or
  `hooks-bundle.json`.** `skills/` and `config/` lived at the repo root, outside the installable
  `cc_session_tools` package, so `setuptools` had no way to include them in the wheel; `ccst.py`'s
  `_discover_source_dir()`/`_discover_bundle()` masked this by falling back to a hardcoded
  `~/repos/claude-code-session-tools/...` path that only ever worked on one machine, with one
  specific checkout location. Relocated `skills/` and `config/` under `src/cc_session_tools/` so
  they're packaged the same way for an editable checkout and an installed wheel, and rewrote the
  discovery functions to resolve them via a package-relative path instead of a fallback that would
  just mask a broken install. Verified end-to-end: built a real wheel, installed it into a clean
  venv with `HOME` pointed at a nonexistent directory, and ran `ccst skills install --apply` for
  real. Along the way, also found and fixed a second, compounding bug: `setuptools`'s package
  auto-discovery silently treated every `skills/<name>/` subdirectory as its own importable
  sub-package, which meant a separate `exclude-package-data` rule (intended to strip each skill's
  dev-only `tests/` directory and `__pycache__` from the wheel) was matching against the wrong
  package and doing nothing. Excluding `skills/`/`config/` from package discovery fixed both at
  once: a wheel's `skills/` payload dropped from 82 entries (41 of them test files, 28 bytecode
  cache) to the 30 files a skill actually needs at runtime.
- **`bash-hard-deny` blocked a script's own tempfile self-cleanup as a destructive operation.** The
  script-file check (and its inline-script/heredoc siblings) flagged any `os.remove`/`os.unlink`/
  `shutil.rmtree` call anywhere in an invoked script, including a `finally:`-block cleanup of a
  file the same script had just created via `tempfile.mkstemp`/`mkdtemp`/`NamedTemporaryFile` — the
  standard create-then-clean-up idiom. This made every skill using that idiom (e.g.
  an email-to-PDF renderer) permanently unusable. The three delete-detection call sites
  now carve out a narrow exemption: a delete call is not flagged if its sole argument is a bare
  variable assigned, earlier in the same content, directly from one of those three
  tempfile-creation calls. A literal path, an attribute access, an untracked variable, pathlib's
  delete-method form, and the Node `fs.*Sync` forms are unaffected and still always flagged.
- **The `ccsched` catch-up digest and inter-session message digest were invisible to the user.**
  Both hooks only emitted `hookSpecificOutput.additionalContext` — injected into Claude's own
  context, but never rendered outside the verbose transcript — so job findings and delivered
  messages went unnoticed. Both now also emit `systemMessage`; `SessionStart`'s catch-up digest
  always emits one (including an explicit "no activity" line when empty), `UserPromptSubmit`'s
  only emits one when there's real content, since it fires on every prompt.

## [2.2.0] - 2026-08-13

### Fixed

- **`ccl`/`ccs --global` silently dropped and under-counted recent sessions.** A relative
  `CLD_SESSION_DIR` could cause `sessions.db` writers to store `project_dir='.'`, which the
  `--global` root filter then silently excluded — and for `--global --limit N`, those excluded
  rows occupied slots in the DB-side `LIMIT N` window ahead of legitimate rows, so fewer than `N`
  results came back even when `N` valid ones existed. `sessions_db.py`'s three writers now reject
  non-absolute `project_dir` at the write boundary, printing a clear stderr diagnostic every time
  instead of failing silently; the `session-tag`/`after-response` hooks skip the write and
  surface the anomaly via their actual visible-output channel (SessionStart's `systemMessage` +
  `additionalContext`, Stop's `systemMessage`) rather than stderr, which a Claude Code hook
  discards on exit 0 outside `--debug` mode; and `ccs.py`'s `--global --limit` path grows its
  DB-side fetch window instead of fetching exactly `N` once, and now warns on stderr whenever a
  corrupted row is found and omitted from a listing.
- **`ccr <fragment>` gave a plain "no sessions match" for a corrupted row, with no pointer to the
  fix.** A `sessions.db` row with a non-absolute `project_dir` is invisible to every `ccr` lookup
  path — the exact-match fast path and `find_matching_sessions` both filter by root, and
  `find_orphan_transcripts` skips it too because its `cc-sessions/<name>/` directory already
  exists on disk. `ccr` now warns on stderr whenever a fragment matches such a row, whether or
  not it also matches a resumable session, and points at `ccst repair sessions`.

### Added

- `ccst repair sessions [--dry-run|--execute]` — a new top-level `repair` command family
  (parallel to the existing `migrate` family) — resolves and fixes sessions.db rows with a
  non-absolute `project_dir` by locating their on-disk `cc-sessions/` directory. Backs up
  `sessions.db` via `db.backup_to()` before `--execute` writes.
- `ccst doctor` now WARNs when any `sessions.db` row has a non-absolute `project_dir`.

## [2.1.1] - 2026-08-06

### Fixed

- **`move-session`'s SessionStart hook no longer fails on macOS's default
  bash.** `sessionstart-pending-rename.sh` used `mapfile`, a bash 4.0+
  builtin, but its `#!/bin/bash` shebang resolves to `/bin/bash` when Claude
  Code invokes it by absolute path — and on macOS that is the system-shipped
  bash 3.2.57 (Apple has frozen it there since the GPLv3 license change).
  Every session start printed `mapfile: command not found` and, under
  `set -euo pipefail`, silently stopped surfacing any real pending-rename
  markers. Replaced with a portable `while read` loop that works on bash
  3.2+.

## [2.1.0] - 2026-08-06

### Added

- **`CCST_SCREENSHOT_DIR` may now list several directories**, separated by the
  platform path separator (`:` on macOS/Linux/WSL, `;` on native Windows); the
  first one that exists wins. This is for setups that sync `settings.json`
  verbatim across machines, where the screenshot directory necessarily differs
  per machine (e.g. `~/Desktop` on macOS vs. `/mnt/c/Users/<user>/.../Screenshots`
  under WSL). A single path keeps behaving exactly as before, including when it
  does not exist.

## [2.0.0] - 2026-08-05

Two independent bugs, both surfaced by one 0.18.0 -> 1.4.1 upgrade: a stranded
settings.json that wedged every session, and a telemetry migration that could
not complete on the normal upgrade path.

### Removed

- **`ccst migrate telemetry --force`.** The flag existed to let the import run
  against a destination DB that already had rows, and its abort message told
  operators to reach for it. Both were wrong. `ccst migrate all` never accepted
  a `--force` (so `ccst migrate all --force` failed in argparse, giving no way
  to act on the advice at all), and for the case operators actually hit —
  post-install hook rows — `--force` was unnecessary, while for the case it was
  written for — a genuine re-run after a partial import — it double-inserted.
  The import now appends unconditionally and refuses a second run on an
  explicit marker instead, so there is nothing left for the flag to do. This is
  the only breaking change and it is why this is a major bump.

### Fixed

- **Hooks removed from CCST stayed registered in `settings.json` forever, and
  wedged the session.** `ccst hooks install` only ever added entries; nothing
  removed one whose hook no longer existed, and nothing else rewrote the file.
  A settings.json written at 0.16.0 therefore still carried `edit-write-audit`,
  `prompt-guard` and `session-end` — deleted or renamed in 0.17.0 — through
  every later upgrade. Because `ccst hooks run` validated the name with
  argparse `choices=`, an unknown name exited **2**, which is Claude Code's
  *blocking* exit code: the stale `prompt-guard` (UserPromptSubmit) swallowed
  every prompt before Claude saw it, and the stale `session-end` (Stop) stopped
  the session from ever ending. Three fixes, deepest first:
  - `ccst hooks run <unknown>` now exits **1** (non-blocking) with a message
    naming the valid hooks and the `ccst hooks uninstall --hook <name> --apply`
    that clears the stale entry. No future hook removal can wedge a session,
    whether or not the prune below has run.
  - `ccst hooks install` now prunes entries naming a hook this build cannot
    dispatch, in the same pass that adds new ones — so a rename drops the dead
    entry and adds its replacement together, rather than leaving both. Entries
    not spelled `ccst hooks run <name>` are never touched. `ccst
    install-everything` inherits this.
  - `ccst doctor` gained `hooks:no-stale`, which **FAILs** for each such entry.
    The existing hook check only looked bundle -> settings, so it reported a
    settings.json full of dead entries as entirely healthy.
- **`ccst migrate telemetry` refused to run on any machine that had opened a
  Claude Code session since installing CCST.** The import aborted if
  `telemetry.db` already had rows — but the hook writer fills that database
  from the first session after install, so the guard fired on the normal
  upgrade path rather than on the rare partial-run it was written for. The
  import now appends alongside the existing rows, and "has this already been
  imported?" is answered by an explicit marker in a new `migrations` table
  rather than by counting rows. Row count could never answer it: a non-empty
  table means the hook writer has been running, which says nothing about
  whether `fires.jsonl` was ever imported.
- **`ccst doctor` reported the telemetry migration as already done when it had
  not run.** Same root cause, opposite symptom: with `fires.jsonl` present and
  `telemetry.db` non-empty, the row-count heuristic downgraded FAIL to WARN,
  and since the SessionStart `pending-migration` hook only surfaces FAILs, the
  operator was never told the import was still outstanding. The telemetry check
  now reads the marker. The other three stores still use row counts and have
  the same latent flaw; tracked in TODO.md.
- **`ccst telemetry` listed the oldest rows in the store as its newest** after
  an import. Appended rows are older by `ts` but get the highest ids, and the
  query ordered by `id DESC`. It now orders by `ts DESC, id DESC` (id remains
  the tie-break — `ts` has whole-second resolution, so bursts of fires do tie).
- **Imported catch-up history would have resurfaced as new scheduler
  activity.** `catchup_events.id` is the per-session surfacing cursor
  (`WHERE id > ?`), so appending historical rows above every cursor's watermark
  would replay old catch-up digests and re-reap jobs that already ran. Every
  cursor is now advanced past the imported rows at the end of the migration
  (`cursor.advance_all_cursors_to`), applying the rule `seed_new_session`
  already applies to a new session: pre-existing history is not news. This
  replaces the old `id == N` alignment with the pre-1.0.0 row-count cursor
  files, which appending necessarily breaks.
- **The telemetry import's verification could fail on a correct migration.** It
  compared a before/after `COUNT(*)` delta, which a concurrent hook fire
  inflates — and this database always has live writers by the time anyone
  migrates. It now uses `sqlite3.Connection.total_changes`, which counts only
  the migration's own writes.

### Changed

- `HOOK_VERBS` / `HOOK_DESCRIPTIONS` moved from `cli.ccst` to
  `lib.hook_registry`, the single source of truth for which hooks this build
  can dispatch. Three consumers now need to agree on that set (the dispatcher,
  the settings.json prune, and the doctor check), which is one more than a CLI
  module should be the home for.
- `lib.db` gained `MIGRATIONS_DDL`, `migration_applied()` and
  `record_migration()` so any store can record a one-shot migration explicitly
  instead of inferring it from row counts.

## [1.4.1] - 2026-08-02

### Fixed

- **The bundled `pdata-verify-all` ccsched job auto-suspended on any machine that hadn't yet
  adopted pdata.** `ccst pdata verify --all-projects` correctly exits 2 for "zero project `.db`
  files found" (plan Decision 8, `2026-07-30-ccst-pdata-verify-and-skills.md`) — a deliberate,
  distinct-from-clean result for interactive callers. But the daily install-time job has no way
  to have adopted pdata before it exists, so on a fresh install this "nothing to verify yet"
  result recurred every day and, with `success_exit_codes` defaulting to `(0,)` for every
  bundled job, counted as 10 consecutive crashes — auto-suspending the job before it ever got a
  chance to run once a project actually had a store. `BundledJob` gained a `success_exit_codes`
  field (defaulting to `(0,)`, unchanged for every other bundled job) and `pdata-verify-all` is
  now registered with `(0, 2)`; a real per-project issue still exits 1, which isn't in that set,
  so it still counts as a failure. Only affects newly-registered installs — an already-suspended
  `pdata-verify-all` on an existing machine needs `ccsched edit pdata-verify-all
  --success-exit-codes 0,2` followed by `ccsched enable pdata-verify-all`, since
  `ccst ccsched-jobs install` never touches an already-registered job id.

## [1.3.1] - 2026-08-02

### Added

- **`ccsched add`/`edit --success-exit-codes`.** A job's exit code contract can now say
  "these codes mean I ran fine, not that I crashed" (default: `0` only, unchanged for every
  existing job). A check-style command like `ccst doctor --drift` legitimately exits 1 to mean
  "found something", but the scheduler previously had no way to distinguish that from a real
  crash, so 10 consecutive weekly "found drift" runs auto-suspended the job — see the paired
  `Fixed` entry below. `ccsched show` prints the configured codes.

- **`ccr` disambiguates duplicate transcripts sharing one session tag.** Hitting Ctrl-L twice
  mid-session leaves a cleared transcript alongside the original, both still tagged with the
  same session name — `ccr <tag>` previously resumed whichever the filesystem/DB scan happened
  to return first, silently, sometimes the blank one. `ccr` now detects when more than one
  JSONL transcript matches the resolved tag and prompts with a numbered picker showing each
  transcript's size and last-updated time; a non-interactive invocation (or more than 10
  candidates) resumes the most recently updated one and prints a warning instead of guessing
  silently.

### Fixed

- **CCST drift reports stopped appearing at session start after silently auto-suspending.**
  `ccst doctor --drift` (run weekly via a user-registered `ccsched` job) exits 1 whenever it
  finds unmuted drift — a documented, intentional signal for scheduled use, not an error. The
  scheduler had no way to tell "exited nonzero on purpose" from "crashed", so persistent
  (legitimate, unmuted) drift caused 10 consecutive "failures" and auto-suspended the job on
  2026-07-26, silencing it. Fixed via the new `success_exit_codes` job field (see `Added`
  above); a job's own crash/timeout accounting now checks against that set instead of a
  hardcoded `!= 0`. Separately, even a healthy run of this job never actually showed its
  findings — the session-start digest only ever rendered a bare `✓ ran <job>` checkmark for a
  successful run, with the drift report's own stdout discarded. A nonzero-but-configured-success
  exit now carries its stdout into the digest as a `⚠ <job> ran with findings:` block, and is
  never folded into the routine-backlog summary line the way ordinary runs are.

- **`ccl`/`ccs` help text no longer contradicts their own behaviour.** Three gaps, all
  reproducible from `ccl --help` alone: (1) `ccl`'s own help heredoc never mentioned `-n`/
  `--limit` even though it silently passes it through to `ccs` and it works; (2) the
  "`--limit` requires `--order-by opened or active`" constraint was documented only inside the
  `-n`/`--limit` help entry, invisible from the usage banner, the epilog examples, or `ccl
  --help`; (3) plain `ccs`/`ccl` (no `--global`) requires a `cc-sessions/` known to `sessions.db`
  under the current directory, silently, with no help text ever saying so or pointing at
  `--global` as the fix. `ccl --help` and `ccs`'s epilog now cover `--limit`'s constraint and
  the `--global` requirement; the "no cc-sessions/" error message itself now names `--global`
  as the fix. Also fixed a stale `docs/data-store-migration-steps.md` verify-step example that
  reproduced the exact `--limit` error from a real user report.

## [1.3.0] - 2026-08-02

### Added

- **`ccst pdata verify` — the integrity-check backstop.** `--project <name> [--full] | --all-projects`
  runs three checks per project: row-count parity against still-archived migration originals,
  `file_path` resolution, and suspiciously-close-in-time double-updates (spec §6.3) — results are
  persisted so `ccst doctor` can report a `pdata-verify:<project>` check cheaply, without doctor
  itself paying the cost of a verify pass. A `pdata-verify-all` `ccsched` job (daily@03:00) is
  provisioned automatically by `ccst install-everything`, feeding doctor rather than paging
  anyone directly.
- **`pm-pdata-schema-design` and `pm-pdata-conflict-resolution` skills.** The first is invoked
  before writing a genuinely new kind of structured data into a project's `ccst pdata` store
  (existing group vs. new group vs. extension table vs. free-text content); the second is invoked
  whenever `ccst pdata update`/`delete` exits 3 (a version conflict), presenting the current-vs-
  attempted diff for reconciliation rather than auto-retrying or silently picking a side.

  Note: `ccst pdata export` (spec §5's remaining `pdata` subcommand) is not designed or
  implemented by this work, nor by any prior `pdata` plan — flagged as the concrete scope for a
  future Plan E. See `docs/superpowers/plans/2026-07-30-ccst-pdata-verify-and-skills.md`.

- **Session-output index + `pm-update-central-files`.** `ccst pdata reconcile-session-output`
  backfills a per-project `session-output` record_group (on `ccst pdata`'s existing schema/CLI)
  from every `cc-sessions/*/out/` file on disk, incrementally via a per-project watermark.
  `ccst ccsched-jobs install` (wired into `ccst install-everything` as a 6th step) provisions a
  7-day job that runs it automatically; `ccst doctor` gets a matching health check. The
  `update-central-files` skill moves here from `claude-code-config-sync`, renamed
  `pm-update-central-files` (establishing the `pm-` prefix for cross-project,
  project-management-family skills), and gains an AUTO item that registers each session's `out/`
  deliverables into the index. See `docs/superpowers/plans/2026-07-30-ccst-pm-update-central-files.md`.

## [1.2.0] - 2026-07-31

### Added

- **`ccst pdata init` — unified per-project data-store init/migration.** New
  `--project <name> [--rehearse <path>] [--write]` verb (spec §7): a dry-run pass classifies
  every file in a project as folder-owned or db-owned (CSV/JSON get an automatic proposal; every
  other file defaults to folder-owned, pending human review), writes a hand-editable
  classification proposal, and — once approved and re-run with `--write` — imports the approved
  entries into that project's `ccst pdata` store, verifies the result, takes a full pre-cutover
  backup, and archives (never deletes) the original source files. A verification failure aborts
  before any file is touched, with every row inserted during that run soft-deleted. `--rehearse
  <path>` runs the whole procedure against a copy with zero effect on the real project or its
  `.db`. `ccst doctor` gains a check that WARNs about archived-but-undeleted migrated-source
  files (manual-delete-only, per spec). Ships with the `pm-project-init` skill, which drives the
  tool and applies the judgement its deliberately conservative classifier defers to a human. This
  is Plan B of the per-project data-store feature, built directly on Plan A's `ccst pdata`
  schema/CLI — `ccst pdata verify`, the `pm-pdata-schema-design`/`pm-pdata-conflict-resolution`
  skills, and any actual per-project migration content are deferred to later work (see
  `docs/superpowers/plans/2026-07-30-ccst-pdata-init-migration.md`'s Scope section).

## [1.1.0] - 2026-07-31

### Added

- **`ccst pdata` — per-project SQLite data store CLI.** New `records`/`schema` subcommands
  (`add`, `get`, `list`, `query`, `update`, `delete`, `restore`, `schema list`, `schema show`,
  `schema add-field`) operate on one SQLite `.db` per project under
  `~/.local/share/claude/project-db/<project>.db`. Every record lives in a `record_group`
  (validated lowercase-hyphenated name); an optional per-group extension table gives structured
  fields real typed/indexed columns without a CCST source change (`schema add-field`).
  `update`/`delete` use optimistic concurrency (`--version`) and surface a current-vs-attempted
  diff on conflict instead of silently overwriting or retrying. This is Plan A of the
  per-project data-store feature — `ccst pdata init`/migration, the `pm-`-prefixed skills, and
  `ccst pdata verify`/`export` are deferred to later plans (see
  `docs/superpowers/plans/2026-07-30-ccst-pdata-core.md`'s Scope section).

### Fixed

- **`ccst skills install --apply` no longer aborts on a stale symlink it manages.** A skill
  symlink under `~/.claude/skills/` left pointing at an old location (e.g. a since-deleted git
  worktree used for local dev/testing) was treated the same as a real user file at that path:
  both required `--force` or the install failed for that skill. `ccst install-everything --apply`
  calls the skills step with `force=False` and no way to override it, so any such stale symlink
  silently failed to (re)install while every other step kept going — `install-everything --apply`
  reported success even though the affected skill(s) were left broken. A dangling symlink under a
  directory this tool itself manages carries no user data, so it's now always safe to repoint on
  `--apply` without `--force`; `--force` is still required to move aside a real (non-symlink) file.

## [1.0.0] - 2026-07-25

0.19.0 (2026-07-14) shipped the data-store SQLite restructure below as a minor bump. In practice
it was breaking: upgrading silently left `ccmsg`, `ccsched`, and session-tag/mute data invisible
until a migration script was run by hand, `ccst doctor` reported that state as a harmless "not
yet created" WARN indistinguishable from a fresh install, and two of the four migration scripts
weren't part of the installed package at all — reachable only from a source checkout, not
`pip`/`uv tool install`. **0.19.0 was yanked from PyPI.** 1.0.0 supersedes it: same restructure,
plus the guard rail that should have shipped with it.

### Added

- **`ccst doctor` `migration-to-1.0.0:<store>` checks** (`ccmsg`/`ccsched`/`sessions`/`telemetry`) that
  distinguish "fresh install, nothing to migrate" (OK) from "upgraded from <1.0.0, legacy data
  still unmigrated" (FAIL) from "migration already ran, old files just not cleaned up yet" (WARN,
  no data at risk). The previous `data-store:<store>` check couldn't tell these apart — an empty
  new store read as "not yet created, expected before first use" whether or not there was live
  data waiting in the old location.
- **`ccst migrate ccmsg` / `ccst migrate telemetry` / `ccst migrate all`.** The `ccmsg` and
  telemetry migrations move from `scripts/migrate_ccmsg_to_db.py` /
  `scripts/migrate_fires_jsonl_to_telemetry_db.py` (dev-only, not packaged) into
  `cc_session_tools.cli.migrate_ccmsg` / `migrate_telemetry`, shipped as `ccst` subcommands like
  their `ccsched`/`sessions` siblings already were. `ccst migrate all` runs all four
  (sessions, ccmsg, ccsched, telemetry) in one pass.
- **`ccsched show <id>`.** Prints one job's full spec (cadence, coalesce, command, surface,
  catchup_window, timeout) and current state (registered_at, last_success, last_attempt,
  consecutive_failures, suspended, in_flight) — `ccsched list` only ever showed a summary row and
  `ccsched status` only shows ledger history, neither surfaced the full picture for one job.
- **`pending-migration` SessionStart hook.** Surfaces `migration-to-1.0.0:<store>` FAILs automatically at
  session start (WARN-only findings — migrated but not cleaned up — stay quiet, since no data is
  at risk). Honours `ccst doctor --mute <name>` so a deliberately-deferred migration doesn't
  renag every session. Cannot run the migration itself — see below.

### Changed

- **Major version bump, not minor.** An on-disk data-store relocation/reformat that can leave a
  user's data silently unmigrated is a breaking change regardless of whether the CLI surface
  changed; see `.claude/CLAUDE.md`'s version policy.
- `docs/data-store-migration-steps.md` updated for the `ccst migrate <store>` subcommands and the
  new doctor checks.

### Fixed

- **`ccsched list` column alignment.** Columns used fixed widths, so a job id or cadence longer
  than the assumed width threw every column after it out of alignment. Widths are now computed
  from the actual data on each run.

### Note on `ccst migrate all` / individual `ccst migrate <store>` commands

None of these can run automatically end-to-end. `ccmsg`, `ccsched`, and `telemetry` migration
each delete their own already-backed-up-and-verified old files as a final step, and the
`bash-hard-deny` PreToolUse hook statically blocks any script containing a delete call from
running inside a Claude Code session — by design, with no bypass. The `pending-migration` hook
above only detects and surfaces the gap; run `ccst migrate all` yourself from a plain terminal.

## [0.19.0] - 2026-07-14 (yanked from PyPI — see 1.0.0)

### Added

- **SQLite data-store migration.** Six flat-file/JSONL/TOML stores moved to
  SQLite (WAL mode) under the new `~/.local/share/claude/` root, each opened
  through a shared connection-setup helper (`cc_session_tools.lib.db.connect()`)
  instead of ad hoc pragma setup per module:
  - `ccmsg` → `ccmsg.db` — closes a retention/claim race (messages could be
    archived out from under an in-flight claim).
  - `ccsched` → `ccsched.db` — closes several registry/state races; per-row
    transactional writes replace whole-file read-modify-write.
  - Session-tag cache + `.last-opened`/`.last-active` activity sentinels +
    doctor-mutes → `sessions.db`. `ccl`/`ccr`/`ccs` session enumeration and
    "most recent N" matching now run one indexed `ORDER BY ... LIMIT` query
    instead of an O(roots × projects × sessions) filesystem walk; `ccs`/`ccr`
    gained a `--limit`/`-n` flag.
  - `~/.cache/claude/logs/fires.jsonl` (+ rotation) → `telemetry.db`. Fixes a
    pre-existing rotation/cursor-desync bug by switching the catch-up cursor
    to a monotonic row id. New `ccst telemetry query` command (filters on
    hook name, verdict, decision, time range).
  - `command-cache.db` and `claude-flags.json` relocated under the new root;
    `claude-flags.json`'s write is now atomic (previously a plain
    non-atomic write).
- **`ccst sessions migrate`** replaces the retired `ccst tags migrate`,
  migrating all three legacy session stores (tag cache, activity sentinels,
  doctor-mutes) into `sessions.db` in one non-destructive, dry-run-capable
  pass.
- **One-shot migration scripts** for each moved store
  (`scripts/migrate_ccmsg_to_db.py`, `scripts/migrate_fires_jsonl_to_telemetry_db.py`,
  `cc_session_tools.cli.migrate_ccsched`, `cc_session_tools.cli.migrate_sessions_db`), each
  following write → verify → tar-backup → (manual) delete — no store is
  auto-deleted by a migration script.
- **`ccst doctor`** gained a data-stores health check (`check_data_stores`)
  confirming all six stores can be opened.
- **`ccst gc report`** extractors for `ccmsg.db`, `ccsched.db`, and
  `sessions.db` replace the flat-file orphan-detection readers they
  superseded.
- **`select-agent-model` bundled skill.** Checked before every `Agent` tool
  dispatch to decide Sonnet-tier vs Opus-tier: Sonnet by default, Opus only
  for substantial design/ambiguity/cross-cutting reasoning or tricky-domain
  code work. The chosen tier is stated in the agent prompt's first line for
  an audit trail.
- **`do-executor-critic-assessor-loop` bundled skill.** A four-role
  orchestrator/executor/critic/assessor pattern for iterating a single
  candidate (document, design, code) through structured critique-and-revise
  rounds via sequential `Agent()` calls, for non-trivial work where quality
  matters more than speed. Documents the decision gate against the two
  other iteration options (single-shot dispatch; the `Workflow` tool's
  judge-panel pattern, which needs explicit user opt-in).

### Changed

- `~/.local/share/claude/<subsystem>.db` (SQLite, WAL mode) is now the
  standard location and format for any new user-added data store in this
  repo — see `.claude/CLAUDE.md`'s "Data store conventions" section.

### Fixed

- `lib/db.connect()`: the just-opened connection handle is now closed if
  pragma/DDL setup fails (previously leaked on a corrupt-file open).
- `lib/db.connect()`: the WAL-mode switch now retries on lock instead of
  immediately raising `SQLITE_BUSY` — SQLite does not honour `busy_timeout`
  for a journal-mode change, so cold-start concurrency (many processes
  creating the same fresh `.db` at once) could previously drop a connection.
- `lib/db.connect(readonly=True)`: the `file:` URI now URL-encodes the path,
  so a path containing `#`, `?`, or a space can no longer be misparsed.
- `bash-hard-deny`'s telemetry-log exfiltration guard now also blocks
  `cat`/`head`/`tail`/`hexdump`/`xxd`/`strings` reads of `telemetry.db`, not
  just `sqlite3` CLI reads (the cleartext columns were readable either way).
- `move-session` now keeps `sessions.db` in sync across a session
  move/rename (previously left a stale source row and no destination row,
  making the moved session briefly undiscoverable via `ccr`/`ccs`).

## [0.18.0] - 2026-07-11

### Added

- **`bash-hard-deny` PreToolUse hook.** Ported from claude-code-config-sync's
  `hooks/pre-tool-use/bash-hard-deny.sh`. A hard-deny gate for Bash commands: it
  categorically blocks destructive deletes (rm/rmdir/unlink/shred), delete-by-move
  into tmp-like locations, the same patterns inside inline python/node scripts,
  script files and heredoc bodies fed to interpreters, `gh api`/`gh release`
  DELETE calls, curl/wget mutating methods, `sudo`, `opentabs ... plugin_mark_reviewed`
  self-approval, and direct reads of the `fires.jsonl` telemetry log; everything
  else is auto-allowed. Runs via `ccst hooks run bash-hard-deny` (PreToolUse,
  matcher `Bash`) and ships in the hooks bundle. One bug fix vs the bash source:
  the fires.jsonl block now targets the real telemetry directory
  (`cccs_hooks.telemetry._DEFAULT_HOOKS_DIR`, `~/.cache/claude/logs`) instead of
  the stale `~/.claude/hooks` path; the `CCCS_FIRES_ACCESS=1` bypass is unchanged.
- **`update-command-cache` bundled skill.** Migrated from claude-code-config-sync;
  curates the SHA-256 command cache used by `bash-security-review`. Shares the
  `CCCS_FIRES_ACCESS=1` convention documented by the new `bash-hard-deny` hook (a
  discipline-maintained shared convention, not an enforced runtime dependency).
- **`reduce-persistent-context` bundled skill.** Measures the fixed per-session
  context footprint (CLAUDE.md files — global and project — skill descriptions,
  MCP tool names, hooks, harness baseline), ranks reduction candidates by
  token-saved-per-risk, and applies approved reductions behind 8-digit
  confirmation. Migrated from a previously unbacked `~/.claude/skills/`
  directory; no functional changes, just the move to
  `skills/reduce-persistent-context/{SKILL.md,scripts/,tests/}` and
  `ccst skills install` symlink deployment.

### Changed

- **`session-tag` hook now also emits the ccd/ccr SessionStart `additionalContext`
  message**, not just the `<session_id>.tag` file. Ported from
  claude-code-config-sync's `cc-wrapper-session-tag.sh`, which is being retired
  in favour of calling `ccst hooks run session-tag` directly. Mode-specific
  wording for `CLD_SESSION_MODE=new` vs `resume`; still a no-op when
  `CLD_SESSION_TAG` is unset (non-ccd/ccr sessions).

### Fixed

- **`ccst hooks run catchup` no longer replays full ledger history for a
  brand-new session.** A new session's cursor defaulted to offset `0`, so its
  first digest read the *entire* `fires.jsonl` history, including old,
  long-since-resolved failure streaks (e.g. 150+ stale `consecutive_failures`
  from a since-fixed job config). `cursor.seed_new_session()` now seeds a new
  session's cursor at the current end of the ledger before reconcile runs, so
  the first digest reflects only activity from that point forward. Wired into
  both the `catchup` hook and `ccsched sweep`'s fixed `cli-sweep` cursor.
- **`ccsched` jobs now auto-suspend after 10 consecutive failures instead of
  storm-retrying forever.** A misconfigured job (e.g. the `ccmsg-dead-letter-sweep`
  incident on 2026-06-27 — 153 consecutive failures over ~2h43m before a human
  noticed) had no backoff: `reconcile_and_launch()` relaunched it on every
  `SessionStart`/throttled `UserPromptSubmit` regardless of how many times it had
  already failed. The detached worker now flips a new `suspended` flag in
  `state.json` once `consecutive_failures` reaches 10, `reconcile_and_launch()`
  skips suspended jobs, and a one-time Telegram push (`notify.py`, direct Bot API
  call — no live session required) fires at the moment of suspension so a
  permanently broken job in a rarely-opened project doesn't go unnoticed. Run
  `ccsched enable <job>` after fixing the job to clear the suspension and resume.
- **`sessionstart-pending-rename` hook's cross-project cleanup command silently
  deleted nothing when `~/cc` is a symlink** (e.g. to an OneDrive sync target).
  GNU `find` does not descend through a directory symlink given as the search
  root unless `-L` is passed, so the printed
  `find ~/cc -name .pending-rename -delete` remedy cleared no markers while
  claiming to have cleared every one. Now prints `find -L ~/cc -name
  .pending-rename -delete`, with a regression test covering the symlinked-root
  case.

## [0.17.0] - 2026-07-09

### Added

- **Tier 0.5 read-only pre-filter in `bash-security-review`.** Piped read-only
  commands (`grep | wc`, `git log | head`, `find | sort`) were classed as
  nontrivial and escalated to Tier-3 LLM review despite no write/exec/network
  risk — 20-30 needless `claude` invocations per busy session. A `has_write_risk()`
  check (`_WRITE_RISK_RE` blocklist) now exits such commands immediately with
  verdict `read-only`; anything with redirection, `tee`, `rm`, `curl`, `ssh`,
  `sudo`, git write ops, or package managers still escalates.
- **`worklog-guard` hook** (`cccs_hooks.worklog_guard`) — PreCompact hook,
  matcher `manual` only, blocks `/compact` when the session's WORKLOG.md is
  stale. Replaces `after-response`'s deleted per-Stop WORKLOG nag: the check now
  fires once, at the moment un-persisted context is actually at risk, and blocks
  rather than warns. Only acts for `ccd`/`ccr` sessions with an existing
  WORKLOG.md; escape hatch `CCCS_ALLOW_STALE_WORKLOG=1`.
- **`ccst install-everything`** — runs all install steps (skills, hooks, shell,
  claude-md) then a `ccst doctor` health check. Dry-run by default; `--apply` to
  write, `--no-pypi` to skip the version-drift check. A first-class, idempotent
  CLI equivalent of the `install-everything.sh` bootstrap script.
- `ccst doctor` prints `Run: ccst install-everything --apply` when it reports any
  WARN or FAIL item.

### Changed

- **`session-end` hook renamed to `after-response`** (`cccs_hooks.session_end` →
  `cccs_hooks.after_response`). The old name implied "once per session", but the
  Stop event fires after every Claude response. Both its nagging checks are gone:
  the uncommitted-changes-on-a-feature-branch warning fired on every ordinary
  mid-task Stop, and the WORKLOG-staleness warning nagged one file ~5,000 times
  with no observed effect (a duplicate-registration bug also fired both twice per
  Stop). What remains is the `.last-active` sentinel touch that `ccs --order-by
  active` depends on.
- **`bash-security-review` pins its Tier-3 LLM escalation to a fixed model**
  (`--model sonnet`, override with `CCCS_REVIEW_MODEL`) instead of inheriting the
  invoking session's default `claude` model, whose cost and behaviour would
  otherwise drift silently.

### Fixed

- **`claude-code-usage --include-children` and the `children` command dropped
  parent sessions for agent subagents.** Subagent JSONL rows share the parent's
  `sessionId` (already billed under it), but `_fold_children` treated them as
  separate children and stripped the parent row from output entirely. It now
  distinguishes hook children (own UUID, separately billed — folded into
  `child_cost_usd`) from subagent children (shared UUID — parent stays visible,
  cost shown as a non-additive `agent_cost_usd` breakdown column), and adds
  `total_cost_usd = cost_usd + child_cost_usd`. Also fixes `sessions.py` to read
  the `customTitle` field.

### Removed

- **`edit-write-audit` hook** (`cccs_hooks.edit_write_audit`) — PostToolUse hook
  dropped with its bundle entry, dispatcher registration, and docs. Its three
  checks no longer earned their keep: the sensitive-path warning duplicated the
  pre-commit git-safety review; the out-of-repo-root check hardcoded `~/repos` as
  the only root (its OneDrive counterpart was stripped in a PII scrub and never
  replaced, so it fired on any work outside `~/repos`); and the WORKLOG.md
  auto-`git add` was a no-op wherever `cc-sessions/` is gitignored, which it
  always is under the convention.
- **`prompt-guard` hook** (`cccs_hooks.prompt_guard`) — UserPromptSubmit hook
  dropped with its bundle entry, dispatcher registration, and docs. It ran a
  credential/prompt-injection regex scan on every prompt in every session; a grep
  of every local transcript for its warning text found zero genuine firings ever.

## [0.16.0] - 2026-06-27

### Changed

- Default path for telemetry log (`fires.jsonl`) and rotation slots changed from
  `~/.claude/hooks/` to `~/.cache/claude/logs/`. Override with `CCCS_HOOKS_DIR`.
- Default path for command-cache DB changed from `~/.claude/hooks/command-cache.db`
  to `~/.cache/claude/logs/command-cache.db`. Override with `CCCS_CACHE_DB`.
- `command-cache.csv` retired; data migrated into `command-cache.db` (see migration
  script `scripts/migrate_csv_to_db.py`).
- Default directory for 8-digit-gate skill markers changed from
  `~/.claude/hooks/markers/` to `~/.cache/claude/markers/`. Override with
  `CCCS_MARKERS_DIR` (falls back to `$XDG_CACHE_HOME/claude/markers`). Marker
  writers (marker-gated skills) must `touch` the new path.

### Added

- **`marker-allow` PreToolUse hook** (`cccs_hooks.marker_allow`). Returns a
  PreToolUse `allow` decision for *exactly* a bare `touch <markers-dir>/<name>`
  command, so marker-gated skills can refresh their
  short-lived TTL marker under `~/.claude/hooks/markers/` without a permission
  prompt. The match is deliberately tight: any shell metacharacter, extra
  argument, flag, or out-of-directory path disqualifies the command, which then
  falls through to the normal permission flow. The hook never denies or blocks.
  Registered on the `Bash` matcher ahead of `bash-security-review`.
- **`cccs_hooks.markers`** module exposing `markers_dir()` as the single source
  of truth for the skill-marker directory, shared by `confirm_8digit` (which
  honours fresh markers as gate exemptions) and `marker_allow`.

### Fixed

- **`catchup` and `messaging-deliver` hooks read the wrong stdin field for the
  event name.** They read `hookEventName` (camelCase - the *output* field name),
  but Claude Code supplies the event on stdin as `hook_event_name` (snake_case).
  The lookup always missed and fell back to a hardcoded default, so on every
  `UserPromptSubmit` the `catchup` hook echoed `hookEventName: "SessionStart"`,
  triggering `Hook returned incorrect event name: expected 'UserPromptSubmit'
  but got 'SessionStart'`. `messaging-deliver` had the mirror bug (defaulting to
  `UserPromptSubmit`, breaking SessionStart and forcing always-incremental
  delivery). Both now read `hook_event_name`. Hook tests now feed the real
  snake_case field and assert the echoed event matches the invoking event.
- **`ccd` could permanently lock a name tag.** When a session failed to start
  after `ccd` had created its `cc-sessions/<date>-<tag>/` scaffold (e.g. `claude`
  aborted on a malformed `settings.json`), re-running `ccd <tag>` refused with
  "already started today" while `ccr <tag>` could not resume a transcript that
  was never written - leaving the tag unusable for the rest of the day. `ccd`
  now reuses the existing directory when it belongs to an *empty* session (no
  transcript, or a transcript with no user-typed messages), recovering the tag.
  A directory whose transcript shows real user input is still treated as a
  genuine duplicate and rejected.

### Removed

- **No-emdash Stop hook** (`no_emdash.py`). The hook injected a correction
  prompt whenever an assistant response contained an em-dash, but in practice
  it was noisy and unreliable. Removed the hook module, its test, the
  `no-emdash` dispatcher verb and description, and the `Stop` bundle entry.
  Uninstall it from an existing settings.json with
  `ccst hooks uninstall --hook no-emdash --apply`.

## [0.15.1] - 2026-06-24

### Fixed

- `uv.lock` version reference updated to match `pyproject.toml` bump to 0.15.0.
- CHANGELOG version-reference link table updated to include all releases since v0.11.0.

### Documentation

- Add superpowers design documents: last-screenshot hook spec and design, Claude.md bootstrap redesign plan.

## [0.15.0] - 2026-06-24

### Added

- **SQLite command cache** (`cache.py` rewrite). Replaces the CSV-backed
  command cache with a WAL-mode SQLite database (`command-cache.db`).
  Two-key lookup: `exact_hash` (SHA-256 of the exact command string) and
  `norm_hash` (SHA-256 of the normalised form). Structurally identical
  commands (e.g. `git checkout feature/a` and `git checkout feature/b`)
  now share a cache entry without an exact-hash match. Stale entries
  (> 90 days) are pruned automatically on every write; `cache_revalidate`
  is removed (superseded by auto-prune). Concurrent-write safety via
  SQLite WAL mode.
- **Command normalisation** (`normalise.py`). Token-aware normalisation
  that collapses variable arguments — branch names, paths, version strings,
  UUIDs, dates, URLs, globs — into typed placeholders (`<ARGS>`, `<PATH>`,
  `<DATE>`, `<UUID>`, etc.). Covers `git`, `find`, `npm`/`pip`/`cargo`,
  and read-only builtins (`ls`, `cat`, `wc`, …).
- **Hook invocation analytics** (`stats.py`, `hook_invocations` table).
  Every `bash-security-review` invocation is now recorded in the SQLite
  cache DB: exit tier (0 allowlist / 2 cache / 3 Claude), verdict,
  whether a heuristic fired, exact hash, and elapsed milliseconds. A
  `cache_efficiency` view aggregates hits vs total by verdict and tier.
- **`cccs-stats` CLI.** New entry point (`cccs-stats`) for efficiency and
  verdict reporting. Reads the `cache_efficiency` view and `hook_invocations`
  table; outputs a human-readable summary and a `file://` URI for direct
  DB inspection.
- **No-emdash Stop hook** (`no_emdash.py`). Detects em-dashes (—) in
  assistant responses and injects a correction prompt to replace them with
  space-surrounded hyphens ( - ). Registered as a `Stop` hook in the bundle.
- **move-session `.tag` file lookup** (step 4 in JSONL disambiguation).
  After a RENAME the move-session skill writes `<uuid>.tag`; this step
  resolves the disambiguation window between RENAME and the user running
  `/rename` inside Claude Code (e.g. a MOVE immediately following a RENAME).

### Fixed

- `bash_security_review.py`: stale-entry filtering moved inside
  `cache_lookup` (was a redundant second check in the caller).
- `test_cache_sqlite.py`: concurrent-write test uses corruption-specific
  assertions (fire_count per distinct key) rather than exact-count assertion,
  eliminating a race-condition flake on macOS.

## [0.14.0] - 2026-06-22

### Added

- **Scheduled-task catch-up.** A new `ccsched` CLI registers local recurring
  jobs in `~/.claude/cc-scheduler/jobs.toml`. Jobs run on a declared cadence
  (`every:`/`every:@from=`/`daily@`/`weekly:`/`monthly:<dom>@`/`monthly:<dow>#<n>@`,
  incl. drift-free anchored fortnightly and nth-weekday-of-month) and are
  reconciled on Claude Code session activity: runs missed while the laptop was
  off are back-filled, coalesced per the job's `coalesce` setting (`one`/`each`).
  Subcommands: `add`, `list`, `edit`, `enable`, `disable`, `remove`, `run`,
  `status`, `sweep`.
- **Detached execution.** The `catchup` hook only reconciles + launches owed
  jobs as detached background workers (`ccsched _run-job`) and surfaces
  previously-completed runs — job commands never run on the session critical
  path, so a slow or numerous backlog never blocks or slows session start. A
  per-job `O_EXCL` in-flight lock (with stale-holder reclamation) is the sole
  overlap guarantee; there is no global sweep lock.
- **`catchup` hooks on both `SessionStart` and `UserPromptSubmit`.**
  SessionStart reconciles+launches+surfaces; UserPromptSubmit surfaces (reaps)
  and reconciles on a throttle, so a job launched at session start surfaces at
  the next prompt in the same session. Surfacing is per-session (per-session
  cursor). Failures never block the session; every action (launch/run/backfill/
  fail/…) is recorded to the shared `fires.jsonl` telemetry ledger.
- **`manage-recurring-cc-jobs-using-ccsched` skill** translates natural-language
  cadence requests into validated `ccsched add` calls and disambiguates `ccsched`
  vs `/schedule` (cloud cron) vs `/loop` (in-session poll).

## [0.13.0] - 2026-06-21

### Added

- **Inter-session messaging.** A new `ccmsg` CLI sends durable, addressed,
  auditable messages between Claude Code sessions (to a session, a project, or a
  free-text description), stored as markdown-with-frontmatter under
  `~/.claude/cc-messages/`. Subcommands: `send`, `deliver`, `read`, `list`,
  `claim`, `archive`. `ccmsg send` resolves the sender's session uuid from
  `$CLAUDE_CODE_SESSION_ID`, the display tag from `$CLD_SESSION_TAG`, and the
  project/partition from the cwd, and routes to the recipient's partition
  automatically, so a send needs only a recipient, subject, and body.
- **Automatic delivery hooks.** A `messaging-deliver` hook fires on `SessionStart`
  (full sweep) and `UserPromptSubmit` (incremental sweep), injecting a compact
  digest as additional context. Auto-read, read-receipts, first-claim-wins claims,
  and 14-day archival are all handled without prompting.
- **`send-session-message` skill** guiding recipient choice, confirmation, and
  composition.
- **`ccst claude-md install/uninstall`** maintains a managed proactive-messaging
  block in the global `~/.claude/CLAUDE.md`.
- **`move-session`** now refreshes message display tags and preserves the
  uuid-keyed delivery cursor across renames and project moves.

### Changed

- `ccst hooks install` now prints a `Hook | Status | Event | Description` table listing every bundled hook, its install status (`install` for new, `already-installed` for existing), the Claude Code event (and matcher) it fires on, and a brief note about what it does. Mirrors the existing `ccst skills install` table format. The `--hook <name>` selector filters the table to a single row.

See [TODO.md](TODO.md) for known follow-up work, including the `notify-user` skill
integration (push notifications when 8-digit confirmation gates fire).

## [0.12.0] - 2026-06-17

### Added

- **`last-screenshot` hook.** A `UserPromptSubmit` hook resolves the newest
  screenshot for the `>lss` token and injects its path into the prompt context.
- **`ccs` session activity tracking.** Records last-opened and last-active times
  per session and extends `ccs --order-by` to sort on them.

### Changed

- Emails sent to the user's own address are now exempt from the 8-digit confirmation gate.
- `move-session` tags sessions with their session name (skill + README updates).

### Fixed

- `ccr` now resumes the correct session by UUID after a rename, and
  `move_session` writes the `.tag` file so renamed sessions stay resolvable.
- The 8-digit confirmation gate short-circuits non-gated tools before any
  verification work.
- `claude-code-usage` guards `_aggregate` against a missing `tool_calls` column.
- `pricing.json` is packaged inside the `claude_code_usage` module so pricing
  data ships with the wheel.

## [0.11.0] - 2026-05-16

### Added

**`ccs` enhancements:**
- List mode: no positional query and no search flags → list all sessions newest-first with exit 0; exit 1 + warning when no sessions exist.
- `--emptiness {only,exclude,any}` flag to filter by whether a session's JSONL transcript contains any user-typed messages. Default: `any` (no behavioural change for existing invocations). Sessions with missing or unreadable transcripts are treated conservatively as non-empty.
- Session-count footer printed on every non-machine-readable run: `ccs: searching N sessions (M empty, K hook) in <scope>`.
- `--help` restructured into named argument groups (Scope, Search mode, Filter, Output, Performance) with a five-example epilog.

**`ccst` enhancements:**
- `ccst hooks install` (zero-arg): auto-discovers bundled `config/hooks-bundle.json` and installs all six default hooks.
- `ccst hooks install --hook <name>`: install one named hook from the bundle.
- `ccst hooks uninstall [--hook <name>]`: remove matching hook entries from `~/.claude/settings.json`. Dry-run by default, `--apply` to write.
- `ccst skills uninstall [--skill <name>]`: remove skill symlinks. Refuses to remove non-symlinks unless `--force`. Dry-run by default.
- `ccst doctor`: health check — PATH for all five CLIs, env vars, `~/.claude/settings.json` validity, hook registrations, skill symlinks, PyPI version drift. Exit 0 if clean, 1 if any WARN or FAIL. `--no-pypi` skips the network check.
- `ccst shell install`: appends a `ccl()` shell function to `~/.bashrc` and/or `~/.zshrc` between sentinel markers. Idempotent.
- `ccst shell uninstall`: removes the sentinel-bracketed block.
- `ccst telemetry trim --max-size N --max-age-days N`: explicit pruning of hook telemetry data.

**Bundled config:**
- `config/hooks-bundle.json`: canonical bundle of all six default hooks (session-tag, prompt-guard, bash-security-review, confirm-8digit, edit-write-audit, session-end).

**New skills:**
- `list-empty-sessions`: wraps `ccs --emptiness only`, reformats output with count summary and copy-pasteable follow-up commands.
- `delete-sessions`: permanently deletes sessions by explicit basename. Four pre-flight checks (basename format, existence, in-session guard, empty-only guard). Dry-run by default; `--execute` requires 8-digit confirmation. Deletes cc-sessions dir, JSONL transcript, .tag file, and optionally `~/.claude/tasks/<encoded>/`.

**Library:**
- `cc_session_tools.lib.sessions.is_empty_session()`: returns True if a session's JSONL transcript contains no user-typed messages.
- `cc_session_tools.lib.sessions.find_jsonl_for_session()`: locates the transcript JSONL for a given session directory.
- `cccs_hooks.telemetry.maybe_rotate()`: auto-rotates `fires.jsonl` when it exceeds 10 MB into numbered slots (`fires.jsonl.1/.2/.3`).
- `cccs_hooks.telemetry_trim`: new module exposing `main()` for the `ccst telemetry trim` subcommand.

**`ccl` shell function:**
- Installed by `ccst shell install --apply`. Wraps `ccs` for list-mode usage (`ccl`, `ccl --global`, `ccl --emptiness only`).

**Docs:**
- `docs/global-claude-md-bootstrap-prompt.md`: self-contained prompt for configuring a user's global `~/.claude/CLAUDE.md` with CCST-aware guidance and interactive 8-digit gate selection.
- `TODO.md`: tracks the `notify-user` skill follow-up (separate public repo + CCST integration).
- `CHANGELOG.md`: this file (retroactive, covers all releases).

### Changed

- README install/upgrade sequence collapsed: single `uv`-primary sequence covering package install, `ccst skills install`, `ccst hooks install`, `ccst shell install`, and `ccst doctor` verification. `pipx` documented as a one-line alternative.
- README "Bundled skills" section updated to cover all five bundled skills.
- README "Hook management CLI" section updated to describe all new subcommands (uninstall, doctor, shell, telemetry).
- README `ccs` table updated with `--emptiness` flag and list-mode documentation.
- README adds `ccl` to the CLIs table and the introductory paragraph.
- `skills/move-session/SKILL.md`: new "Design decisions" section explaining why historical references in WORKLOG / earlier messages are not rewritten (historical record integrity) and why the SKILL.md uses `~/.claude/skills/move-session/scripts/...` paths (the skill directory is a symlink into the installed source).
- Telemetry rotation scheme changed from weekly 512 KB gzip files (`fires.YYYY-WW.jsonl.gz`) to 10 MB numbered slots (`fires.jsonl.1/.2/.3`). Tools that pattern-matched `fires.*.jsonl.gz` need updating.
- Skill renamed from `claude-usage` to `analyse-cc-usage` to match verb-first naming convention.

### Fixed

- Remaining personal identifiers scrubbed from `docs/superpowers/plans/` and any files introduced by parallel streams.

## [0.10.1] - 2026-05-11

### Fixed

- Replace personal paths in `cccs_hooks.session_tag` docstring and tests; bump to 0.10.1.

## [0.10.0] - 2026-05-11

### Added

- `cccs_hooks.session_tag`: new SessionStart hook that writes `<uuid>.tag` files, giving `claude-code-usage` a persistent mapping from session UUID to the `ccd` name tag.
- `ccst skills install` subcommand: symlinks all bundled skills into `~/.claude/skills/`. Dry-run by default, `--apply` to write, `--force` to replace wrong-target symlinks.
- `ccr --include-orphans`: also consider sessions whose `cc-sessions/` directory is missing (resume by transcript UUID only).

### Changed

- macOS added to CI test and install-check jobs.

## [0.9.0] - 2026-05-11

### Added

- `ccst skills install` subcommand (initial version, later extended in 0.10.0).
- macOS CI coverage.

### Fixed

- Remove `cccs` dependency from `ccst hooks install`.
- Remove `.resolve()` from `transcript_dir_for_project` to fix path handling on macOS.

## [0.8.0] - 2026-05-10

### Added

- `ccst` umbrella CLI with `hooks install` and `hooks run <name>` subcommands.
- `cccs_hooks` Python package (moved from a separate repository): `telemetry`, `transcript`, `confirm_8digit`, `cache`, `bash_security_review`, `edit_write_audit`, `prompt_guard`, `session_end` modules.
- `ccst --version` flag.

### Fixed

- Drop Python 3.10 from CI matrix (minimum supported version is now 3.11).

## [0.7.0] - 2026-05-10

### Added

- `--debug` flag and `CCX_DEBUG` environment variable for verbose output in `ccs`, `ccr`, and `ccd`.
- `ccs`: interactive 1-9/0 picker for ≤10 results with automatic exec into `ccr`.
- `ccs`: OSC 8 terminal hyperlinks on session basenames.
- `ccs`: "did you mean?" suggestion on zero results.
- `ccs`: `CCS_DEFAULT_GLOBAL` env var and `--local` override flag.
- `ccs`: `--json` and `--null` machine-readable output flags.
- `ccs`: `--since`, `--before`, `--days` date-range filters.
- `ccs`: `--exclude-hooks` flag to filter hook-security-check sessions.
- `ccs`: include transcript JSONL files in `--contents` search.
- `ccs`: batched `rg` calls with iterative ETA estimate.
- `ccr`: interactive 1-9/0 picker for 2-10 matching sessions.
- `ccr`: exact-match fast-path that skips enumeration for full basenames.
- `ccr`: fail-fast with clear message when `claude` is not on `$PATH`.
- `ccr`: validate and pass through recognised `claude` flags.
- `lib/claude_flags.py`: runtime enumeration of recognised `claude` CLI flags.
- `lib/picker.py`: shared 1-9/0 session picker used by `ccs` and `ccr`.
- `lib/debug.py`: `CCX_DEBUG` env-var support shared across CLIs.
- CI: release workflow — build, GitHub Release, PyPI OIDC publish.
- CI: `uv`-based build, Python 3.13 support, `install-check` job.

### Fixed

- CCX_DEBUG env var no longer leaks across invocations.
- Context deduplication in `ccs` search results.
- Picker sort order.
- CI fragility fixes.

## [0.6.0] - 2026-05-10

### Added

- `[dev]` extras group with `pytest`; version bumped to 0.6.0.
- Python 3.13 classifier.
- `lib/sessions.transcript_dir_for_project()`.

## [0.5.x] - 2026-05-10

### Added

- `claude-code-usage` CLI and `analyse-cc-usage` skill imported from an external repository.
- `--exclude-hooks` flag on the `query` subcommand.
- Session metadata parsing: `is_sidechain` and `initiation_type` columns; `parse_session_metadata()`.
- `load_jsonl_titles()` and cache update for session names.
- Persistent Parquet cache with `MANIFEST_VERSION 3`.

## [0.4.x] - 2026-05-09

### Added

- `find-claude-code-session` and `move-session` skills imported into the repository.
- `RootsConfigError`: explicit errors when roots env vars are missing or invalid.
- `docs/design.md`: architecture overview and env-var contract.

### Fixed

- Tighter threshold for sibling-project suppression guard in `ccd` typo prompts.
- `requires-python` reverted to `>=3.10` (later raised again).

## [0.3.x and earlier] - 2026-05-09

### Added

- Initial public release of `ccd`, `ccr`, `ccs` CLIs.
- `CLAUDE_SESSION_TOOLS_REPO_ROOT` and `CLAUDE_SESSION_TOOLS_PROJ_ROOT` environment variables replacing file-based roots config.
- Levenshtein typo protection for `ccd` under the strict root.
- `lib/rules.py`, `lib/roots.py`, `lib/sessions.py`, `lib/prompts.py`, `lib/tasklist.py`.
- `--version` flag on all three CLIs.
- `.gitignore` entry for `.worktrees/`.

[Unreleased]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.13.1...HEAD
[6.13.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.13.0...v6.13.1
[6.13.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.12.1...v6.13.0
[6.12.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.12.0...v6.12.1
[6.12.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.11.0...v6.12.0
[6.11.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.10.1...v6.11.0
[6.10.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.10.0...v6.10.1
[6.10.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.9.0...v6.10.0
[6.9.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.8.0...v6.9.0
[6.8.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.7.1...v6.8.0
[6.7.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.7.0...v6.7.1
[6.7.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.6.0...v6.7.0
[6.6.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.5.0...v6.6.0
[6.5.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.4.0...v6.5.0
[6.4.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.3.0...v6.4.0
[6.3.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.2.0...v6.3.0
[6.2.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.1.0...v6.2.0
[6.1.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v6.0.0...v6.1.0
[6.0.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.17.2...v6.0.0
[5.17.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.17.1...v5.17.2
[5.17.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.17.0...v5.17.1
[5.17.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.16.0...v5.17.0
[5.16.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.15.0...v5.16.0
[5.15.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.14.0...v5.15.0
[5.14.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.13.0...v5.14.0
[5.13.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.12.0...v5.13.0
[5.12.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.11.0...v5.12.0
[5.11.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.10.0...v5.11.0
[5.10.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.9.1...v5.10.0
[5.9.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.9.0...v5.9.1
[5.9.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.8.2...v5.9.0
[5.8.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.8.1...v5.8.2
[5.8.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.8.0...v5.8.1
[5.8.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.7.0...v5.8.0
[5.7.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.6.0...v5.7.0
[5.6.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.5.0...v5.6.0
[5.5.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.4.5...v5.5.0
[5.4.5]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.4.4...v5.4.5
[5.4.4]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.4.3...v5.4.4
[5.4.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.4.2...v5.4.3
[5.4.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.4.1...v5.4.2
[5.4.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.4.0...v5.4.1
[5.4.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.3.0...v5.4.0
[5.3.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.2.0...v5.3.0
[5.2.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.1.1...v5.2.0
[5.1.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.1.0...v5.1.1
[5.1.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v5.0.0...v5.1.0
[5.0.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.6...v5.0.0
[4.18.6]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.5...v4.18.6
[4.18.5]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.4...v4.18.5
[4.18.4]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.3...v4.18.4
[4.18.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.2...v4.18.3
[4.18.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.1...v4.18.2
[4.18.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.18.0...v4.18.1
[4.18.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.17.2...v4.18.0
[4.17.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.17.1...v4.17.2
[4.17.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.17.0...v4.17.1
[4.17.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.16.0...v4.17.0
[4.16.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.15.0...v4.16.0
[4.15.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.14.0...v4.15.0
[4.14.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.13.0...v4.14.0
[4.13.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.12.1...v4.13.0
[4.12.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.12.0...v4.12.1
[4.12.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.11.0...v4.12.0
[4.11.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.10.0...v4.11.0
[4.10.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.9.0...v4.10.0
[4.9.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.8.0...v4.9.0
[4.8.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.7.0...v4.8.0
[4.7.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.6.0...v4.7.0
[4.6.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.5.0...v4.6.0
[4.5.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.4.0...v4.5.0
[4.4.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.3.0...v4.4.0
[4.3.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.2.1...v4.3.0
[4.2.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.2.0...v4.2.1
[4.2.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.1.3...v4.2.0
[4.1.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.1.2...v4.1.3
[4.1.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.1.1...v4.1.2
[4.1.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.1.0...v4.1.1
[4.1.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.0.2...v4.1.0
[4.0.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.0.1...v4.0.2
[4.0.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v4.0.0...v4.0.1
[4.0.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.16.2...v4.0.0
[3.16.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.16.1...v3.16.2
[3.16.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.16.0...v3.16.1
[3.16.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.15.1...v3.16.0
[3.15.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.15.0...v3.15.1
[3.15.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.14.0...v3.15.0
[3.14.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.13.0...v3.14.0
[3.13.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.12.2...v3.13.0
[3.12.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.12.1...v3.12.2
[3.12.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.12.0...v3.12.1
[3.12.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.11.1...v3.12.0
[3.11.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.11.0...v3.11.1
[3.11.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.6...v3.11.0
[3.10.6]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.5...v3.10.6
[3.10.5]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.4...v3.10.5
[3.10.4]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.3...v3.10.4
[3.10.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.2...v3.10.3
[3.10.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.1...v3.10.2
[3.10.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.10.0...v3.10.1
[3.10.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.9.2...v3.10.0
[3.9.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.9.1...v3.9.2
[3.9.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.9.0...v3.9.1
[3.9.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.8.0...v3.9.0
[3.8.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.7.1...v3.8.0
[3.7.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.7.0...v3.7.1
[3.7.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.6.1...v3.7.0
[3.6.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.5.3...v3.6.1
[3.5.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.5.2...v3.5.3
[3.5.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.5.1...v3.5.2
[3.5.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.5.0...v3.5.1
[3.5.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.4.0...v3.5.0
[3.4.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.3.3...v3.4.0
[3.3.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.3.2...v3.3.3
[3.3.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.3.1...v3.3.2
[3.3.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.3.0...v3.3.1
[3.3.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.2.1...v3.3.0
[3.2.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.2.0...v3.2.1
[3.2.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.14.0...v3.0.0
[2.14.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.13.0...v2.14.0
[2.13.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.12.5...v2.13.0
[2.12.5]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.12.4...v2.12.5
[2.12.4]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.12.3...v2.12.4
[2.12.3]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.12.2...v2.12.3
[2.12.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.12.1...v2.12.2
[2.12.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.12.0...v2.12.1
[2.12.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.11.2...v2.12.0
[2.11.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.11.1...v2.11.2
[2.11.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.11.0...v2.11.1
[2.11.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.10.1...v2.11.0
[2.10.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.10.0...v2.10.1
[2.10.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.9.0...v2.10.0
[2.9.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.8.2...v2.9.0
[2.8.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.8.1...v2.8.2
[2.8.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.8.0...v2.8.1
[2.8.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.7.2...v2.8.0
[2.7.2]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.7.1...v2.7.2
[2.7.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.7.0...v2.7.1
[2.7.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.6.0...v2.7.0
[2.6.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.4.0...v2.5.0
[2.4.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.3.0...v2.4.0
[2.3.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.1.1...v2.2.0
[2.1.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v1.4.1...v2.0.0
[1.4.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v1.3.1...v1.4.1
[1.3.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/2b7f734f...v1.0.0
[0.19.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.18.0...2b7f734f
[0.18.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.15.1...v0.16.0
[0.15.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/raffishquartan/claude-code-session-tools/compare/v0.5.0...v0.6.0
