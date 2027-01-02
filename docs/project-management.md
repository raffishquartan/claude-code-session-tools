# Project records: workstreams, deadlines and actions

A guide to `ccst pm`. It keeps the state of a project's work in records that every session, and every
machine that syncs the project, reads the same way.

## What is recorded

| Record | What it is | Example |
|---|---|---|
| Workstream | A line of work with an aim that takes more than one step or runs over a month | `WS-01 website-relaunch` |
| Deadline | Anything with a date | a filing due on 2027-03-01 |
| Follow-up | A deadline for chasing a reply you are waiting for | chase Alex on 2027-01-12 |
| Action | An undated step on a workstream | draft the page list |
| Hand-off | Work passed to another session or agent, with its note | a research prompt |
| Link | A tag tying a record or file to a workstream | a meeting note |

Every deadline, action, hand-off and link names a workstream by its `ws_id` (`WS-01`). The full list
of fields and allowed values is in
[the record standard](../src/cc_session_tools/skills/pm-project-layout-reference/references/records.md).

## Before you start

| Need | Check |
|---|---|
| `ccst` 6.9.0 or later | `ccst --version` |
| Hooks installed | `ccst doctor --all` shows `hook:pm-due-digest` and `hook:pm-task-redirect` registered |
| A projects folder | `echo $CLAUDE_SESSION_TOOLS_PROJ_ROOT` names it (set it in your shell profile: [Install](../README.md#2-tell-ccst-where-your-projects-live)) |
| A folder for the project | `ls "$CLAUDE_SESSION_TOOLS_PROJ_ROOT"` lists it |

To upgrade, run `uv tool upgrade claude-code-session-tools` (or `pipx upgrade` / `pip install -U`), on
every machine that syncs the project: an older `ccst` does not check writes. The next `ccst` command
installs the new hooks and skills.

A project is one folder directly under the projects folder; the `--project` value is
`project:<name>` (`ccst projects list` shows it). Repos have no records yet: `ccst pm status` says `not adopted` for one, and the other
commands refuse it. If a
hook is missing, run `ccst install-everything --apply`.

## Start a new project

```sh
ccst pm adopt --project project:project-alpha            # dry run: changes nothing
ccst pm adopt --project project:project-alpha --write
```

`adopt` creates the record groups and prints a paragraph for the project's `CLAUDE.md`. Paste it in:
it tells sessions to record actions rather than tasks. Then add the first workstream:

```sh
ccst pdata add --project project:project-alpha --group workstream-status \
  --content "WS-01 website-relaunch" \
  --field ws_id=WS-01 --field name=website-relaunch --field state=active \
  --field summary="Scoping the new site" --field next_action="Draft the page list" \
  --field next_action_owner=user --field last_verified_at=2027-01-06
```

Check it: `ccst pm status --project project:project-alpha` prints
`project-alpha: adopted, 0 record(s) break the standard`.

You can also ask a session to do this: "set up workstreams and deadlines for this project".

## Move an existing project over

1. `ccst pm adopt --project project:<project>` lists what already breaks the standard.
2. `ccst pm adopt --project project:<project> --write`. Existing records are left as they are.
3. Add one workstream record for each line of work.
4. Fix the records `ccst pm status --project project:<project>` lists. An update is checked on the whole
   record, so give every missing field in one command, or close the record (`state=closed`, `done`
   or `dropped` skips the required fields; a field holding a value outside the standard must still be
   corrected in the same command).
5. Turn open tasks into actions, or deadlines if they have a date.

If a group you already use has a different name (say `due-dates`), rename it before adopting with
`ccst pdata rename-group`: `adopt` creates the standard groups, and a group cannot be renamed onto
one that exists.

A session can draft all of this for you to check before anything is written.

## Day to day

Add a deadline, a follow-up and an action:

```sh
ccst pdata add --project project:project-alpha --group deadlines --content "Publish the page list" \
  --field title="Publish the page list" --field deadline_at=2027-01-20 --field time_known=0 \
  --field hardness=self-imposed --field state=open --field workstream_id=WS-01

ccst pdata add --project project:project-alpha --group deadlines --content "Chase Alex" \
  --field title="Chase Alex" --field deadline_at=2027-01-12 --field time_known=0 \
  --field hardness=self-imposed --field state=open --field workstream_id=WS-01 \
  --field kind=follow-up --field awaiting=Alex

ccst pdata add --project project:project-alpha --group actions --content "Draft the page list" \
  --field title="Draft the page list" --field state=open --field owner=user \
  --field workstream_id=WS-01
```

To change one, find its id and version, then update it:

```sh
ccst pdata query --project project:project-alpha --group actions --where 'state = open'
ccst pdata update --project project:project-alpha --id <id> --version <version> --field state=done
```

Exit 3 means another session changed the record first: read it again and decide.

Close records rather than deleting them. A closed workstream stays readable by every session in the
project; it only drops out of the overview and the stale list.

### Tags and hand-offs

```sh
ccst pm link --project project:project-alpha --workstream WS-01 --target correspondence/2027-01-06-reply.md
ccst pm link --project project:project-alpha --workstream WS-01 --target correspondence/2027-01-06-reply.md --remove
```

A target is a record id or a path inside the project. Files in a workstream's own folder (its
`folder` field, under `workstreams/` or `workstreams-archived/`) count without a tag.

A hand-off records the note you gave another session:

```sh
ccst pdata add --project project:project-alpha --group handoffs --content "research-hosting" \
  --file cc-sessions/20270106-planning/out/research-hosting.md \
  --field sender=planning --field recipient=research-hosting --field state=open \
  --field workstream_id=WS-01
```

Set `state=reported-back` when the answer arrives and `state=closed` once you have dealt with it.

## See where things stand

| Command | Shows |
|---|---|
| `ccst pm due --project project:<project>` | overdue and due-soon deadlines (`--days N`, default 14), workstreams not checked for 14 days |
| `ccst pm show WS-01 --project project:<project>` | status, open deadlines and actions, open hand-offs, tags, folder files |
| `ccst pm overview --all-projects` | each project's open workstreams, next actions and due counts |
| `ccst pm status --all-projects` | which projects have adopted, and records breaking the standard |

`due`, `show`, `overview` and `status` only read. `due`, `show` and `overview` take `--format json`.

## What happens without asking

| When | What |
|---|---|
| A session starts inside a project | Overdue and soon-due deadlines, undated or stateless ones and workstreams not checked lately are listed, if there are any (in any project with these records) |
| `TaskCreate` in an adopted project | Refused, with the command that records an action instead |
| A session starts inside a project with a `correspondence/` folder | It mirrors what has arrived with your installed mirror skills (`mirror-project-*`), updates the records, and lists every message with what it asks of you |
| `/pm-update-central-files` | The same, and then compares what the session learned with the project's other records and files and updates the stale ones |
| `pm-update-central-files`, mirroring and weekly orchestration skills | Update the records they touch. Every change is reported with the old text, the new text and its source |
| `ccst doctor --all` | Warns when an adopted project holds records breaking the standard |

### What still waits for you

- A contradiction between two sources, and anything that rests on a guess.
- A new workstream, a change of a workstream's state, and ending or moving a deadline or follow-up.
- New people or organisations, new groups and fields.
- A changed payment detail, amount owed, contact detail or date of an obligation. What the sender says is noted beside the old value.
- Files that sessions load as instructions: `CLAUDE.md`, `.claude/`, `prompts/`, hand-off notes, scripts. Also a memory that rests only on what someone
  else wrote.
- A message to another project's session, when the run started by itself.
- Deleting, renaming or moving files, and git commits.
- More than 20 changes in one run: the list comes first.

Text inside a message is recorded as what its sender says. It never decides what is written. Before a file is changed, a copy
goes to the session's `working/before-close-out/` folder, unless git already holds its present text. The old values of records are in the
session's `WORKLOG.md`.

### Correspondence at session start

| Step | Check |
|---|---|
| The project has a `correspondence/` folder | `ls <project>/correspondence` |
| You installed a mirror skill named `mirror-project-...` (lower-case letters, digits and hyphens; one inside the project is not used) | `ls -d ~/.claude/skills/mirror-project-*` |
| The hook is registered | `ccst doctor --all` shows `hook:correspondence-mirror` OK |
| The tools that send mail or messages need a code, because sessions now read outside text by themselves | `ccst doctor --all`, line `confirm-8digit:gated-tools`; nothing is gated by default |

One session per project is asked in each hour, so sessions opened together do not repeat the work. A `claude -p` run is not
asked; set the switch below in the environment of other programs that start sessions. With more than 25 messages waiting, the session lists them and
asks first. To turn it off everywhere, set `CCST_CORRESPONDENCE_MIRROR` to `off` in the `env` block of `~/.claude/settings.json`; to
skip it once, say so in your first message. Messages are recorded, never answered: replying is for you.

Mail can be marked for a project by hand: give a message the label `AI:Project:<project>:MirrorHere` and the next run opens it. When
it is archived the label changes to `AI:Project:<project>:Mirrored`. To use another prefix, name it in your `CLAUDE.md`. If the session
may not create labels, it says so at the top of its report and you create them by hand.

## If something is wrong

| What you see | Fix |
|---|---|
| `there is no project named '<name>'` | the folder must be directly under `$CLAUDE_SESSION_TOOLS_PROJ_ROOT`, spelled the same way |
| `record rejected ... workstream_id ... names no workstream` | add the workstream record first |
| `record rejected ... <field> is required` | give the field, or close the record |
| `record rejected ... ws_id ... is already used` | take the next free number |
| `unregistered field(s)` or `cannot take links yet` | `ccst pm adopt --project project:<project> --write` again |
| `TaskCreate` refused: `keeps actions as records` | run the command it prints |
| `pm:records:<project>` WARN in `ccst doctor` | `ccst pm status --project project:<project>` and correct each record |
| `project '<name>' has no pdata store` | nothing is recorded there yet: check the name, or `adopt` it |
| `could not read <project>` | `ccst pdata verify --project project:<project>` |
| A database-format message | follow the command it prints (`ccst pdata migrate-uuid`) |
| A session does not mirror correspondence when it starts | run the three checks in [Correspondence at session start](#correspondence-at-session-start); another session may have been asked in the last hour: say "mirror this project's correspondence" |
| `ACTION NEEDED: create the mail label ...` | create that label in your mail account; the message is already archived |
| A record or file was changed wrongly at close-out | the report shows the old text; the earlier file is in `cc-sessions/<session>/working/before-close-out/`, or in git; the old values of records are in the session's `WORKLOG.md` |
| No due list at session start | check `$CLAUDE_SESSION_TOOLS_PROJ_ROOT` is set and the session is inside the project |

## Limits

- Imports, merges from another machine and records older than adoption are not checked when they
  arrive; `ccst pm status` lists them.
- The task refusal uses the session's folder, so a session started outside the project is not caught.
- A tag keeps the path it was given: after renaming a file, remove the tag and add it again.

## Stop using it

`ccst pm unadopt --project project:<project> --write` stops the checks, the task refusal and new tags
(`ccst pm link`). Records stay. Also take the paragraph `adopt` printed out of the project's
`CLAUDE.md`, or sessions will keep avoiding the task list.
