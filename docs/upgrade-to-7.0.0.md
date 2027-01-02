# Upgrade from 6.x to 7.0.0

7.0.0 wants to know of every name whether it is a project or a repo: `project:<name>` or `repo:<name>`. So it keeps records and messages in another
form, and refuses names without their kind. One command does the work: `ccst upgrade`. Any 6.x can go straight to 7.0.0 or later.

What changes, and who changes it:

| What | Changed by |
| --- | --- |
| Record stores: `project-db/<name>.db` becomes `project-db/projects/<name>.db` | the first `ccst`, `ccp`, `ccd` or `ccr` after the installation, or `ccst upgrade` |
| Recipient and sender of messages, mutes of `ccst doctor` for one project | the same |
| Names in your `CLAUDE.md` files, prompts and skills | `ccst upgrade`, after you said yes to the diff |
| Names in your global `~/.claude/CLAUDE.md` and in scheduled jobs | you; `ccst upgrade` gives each line |
| Task lists of Claude Code: `~/.claude/tasks/<name>` becomes `project--<name>` or `repo--<name>` there | the next `ccd` or `ccr` in that folder, when no session is open there |
| A task list that a project and a repo of one name shared | you; `ccst upgrade` gives the command for each of the two |

Records, their ids, published dumps and message folders do not change, so a machine that still has 6.x goes on sharing them.

A message only gets `project:` or `repo:` before the names that it has. Where the kind is not certain, the name stays and a sender is shown as
`<name> (kind not recorded)`. That can be a name that both a project and a repo have, or neither, such as the one of a subfolder that a message was sent from. To answer such a message, send to its session:
`ccmsg read <id>` shows it as `from_uuid`, for `ccmsg send --to-session <from_uuid>`.

You need not close your sessions. A command that runs in an old version at that moment writes before its store moves, and is copied, or gets an error.

## Steps

### 1. Look at what you have

```sh
ccst --version
ccst doctor
ccsched disable pdata-sync-hourly
```

Check: the version is 6.0.0 or later. With an older one, follow the major versions in [CHANGELOG.md](../CHANGELOG.md) first. Solve what `ccst doctor` FAILs. The last command
keeps an old version from loading published records while they move; `ccsched list` shows the job as disabled.

If your version has `ccp run` (6.22.0 or later), no unattended run may be under way in a project where you start them: `ccp status project:<name>` shows
`last run: ..., running` for one. Wait for its end, or `ccp stop project:<name>` (before 6.24.0, both take the name without `project:`). The upgrade looks at all projects itself and refuses while there is one.

### 2. Install

```sh
uv tool upgrade claude-code-session-tools                 # installed from a package index
uv tool install --reinstall <clone>                       # installed from a clone of the repository
ccst --version
```

Give the one of the first two that fits. Check: it says 7.0.0 or later.

This moves nothing yet, but the next `ccst`, `ccp`, `ccd` or `ccr` does, also one that an open session or a job starts. So the records can have moved by the
time you come to step 3 or 4. That is fine: nothing is left out, and both steps say so.

### 3. See what will be done

```sh
ccst upgrade --dry-run
```

Check: below "Records and messages", no line starts with `In the way of 7.0.0`. If one does, see the table of errors: `ccst upgrade` would refuse for the
same reason. Below "Names in your instruction files", each change is the word `project:` or `repo:` and nothing else. Nothing was changed.

If a file there is shared with another machine, that machine needs 6.24.0 or later first: an older one takes `project:<name>` for the name of a new project.

### 4. Upgrade

```sh
ccst upgrade
```

It makes a backup, moves the records and messages, shows the changes of your files and asks. `y` changes them and keeps a copy of each; anything else leaves
them. Then it lists jobs with names to correct and the task lists that will move, runs the health check, and says what is left.

Check: it names the backup, and the stores that moved are as many as `ccst projects list` shows with records. When another command moved them before, it
says `in the form of 7.0.0 already` and names the backup of that run.

Then turn the job on again, and check with `ccsched list`:

```sh
ccsched enable pdata-sync-hourly
```

### 5. Do what is left

`Left to do` at the end has one line for each thing: a line of your global `CLAUDE.md`, a job (`ccsched edit <job> --command ...`), a finding of the health check.
When you have done them:

```sh
ccst upgrade
```

Check: it ends with `Nothing.` and exit code 0. A FAIL of `ccst doctor` counts as left to do too, also one that has nothing to do with the upgrade. You can run it as often as you like. Names that are perhaps in no command, for example in a
comment, are shown and do not count as left to do.

### 6. Start your sessions again

Set both `CLAUDE_SESSION_TOOLS_PROJ_ROOT` and `CLAUDE_SESSION_TOOLS_REPO_ROOT` first, if you have both kinds of folder: a list that a project shared with a repo is
only seen as shared when both are set.

An open session keeps the task list that it began with, and a second one beside it gets the same. So close the sessions of a project once, then start with `ccd` or
`ccr`. Check: it prints `the task list of project:<name> is now ...` with the place of a copy, and the session still lists its tasks. Later,
`ccst upgrade` says below "Task lists" which ones have yet to move; they do not count as left to do.

### 7. Later

The backup is in `~/.local/share/claude/project-db/migration-backups/names-7.0.0-<time>/`, with a list of its content in `manifest.json`. A run that was
interrupted leaves one of its own, whose name ends with `.unfinished` when it was not complete; `ccst upgrade` says how many there are. Nothing removes them. Remove them when
you have worked with 7.0.0 for some weeks. The copies of task lists are beside it, in `task-lists/`. Leave the small `.db` files directly in `project-db/`: each keeps an older ccst from beginning an empty
store there.

## Go back to 6.x

Go back to 6.26.1, not to an older version: it is the last one before 7.0.0, and it understands the corrected names in your files. Everything that you recorded in 7.0.0 stays.

1. Close your sessions, and use a plain terminal in which both root variables are set: a task list stays while a session is open in its folder, also the one that
   gives the command, and when its folder is not found. Dry run: `ccst names rollback`. Check: it names the number of stores and
   task lists. A line that starts with `Note:` names a list that stays, and why.
2. `ccst names rollback --write`. Check: it says that the records are in the form of 6.x again, and names a backup.
3. Install 6.26.1 from your clone of the repository. It is on no package index. `<clone>` is the full path of the clone, which starts with `/`, and the clone must have the
   tag: the first command prints `v6.26.1`, or nothing when it does not. Look at that before step 2.

   ```sh
   git -C <clone> tag --list v6.26.1
   uv tool install --reinstall "git+file://<clone>@v6.26.1"
   ```

   Check: `ccst --version` says 6.26.1, and `ccst pdata list --project project:<name> --group <group>` shows your records.

Between 2 and 3, 7.0.0 refuses the records, and begins none for a new project. To go forward again instead, run `ccst upgrade`.

Your files can stay as they are. If you want their old text, `ccst names rewrite --undo <time>` puts it back; do it before step 3.

## Errors

| Message | Cause and fix |
| --- | --- |
| `the records of ... have not been moved to the place that 7.0.0 uses` | Something was in the way when ccst wanted to move them. `ccst upgrade` says what |
| `the disk has ... free and the copies need ...` | Each store is copied twice: once as the backup, once to its new place. Make room and run `ccst upgrade` again |
| `... is ccst 6..., which cannot use the records after their move` | There is a second, older installation on your PATH. Upgrade it, or remove it |
| `... cannot be written to now (database is locked)` | A command or session is writing. Try again in a moment |
| `the unattended run ... is under way` | Wait for its end, or `ccp stop project:<name>` |
| `another ccst is moving the stores now` | Two commands started at once. Try again when the first has ended |
| `... is damaged` | SQLite cannot read the store. Move the file out of the folder and keep it, run `ccst upgrade`, then `ccst pdata rehydrate --project project:<name>` loads the published records. Or put a good copy in its place |
| `could not be checked: ...` | The file is no store, or you may not read it. Look at it; move a file that is no store out of the folder |
| `has to move to ..., which exists and holds something else` | Two different stores for one project. Look at both, move the wrong one out of the folder, and run `ccst upgrade` |
| `... differ only in case: the store ... has no folder of its own spelling` | Rename the folder as the message says |
| `... cannot be read, so it is not certain which names are projects` | A root is not there or closed. Mount its drive, give access to it, or correct the variable |
| `does not hold the same as ...` | The copy was not equal, so it was not used. The records stay where they were. Check the disk, then `ccst upgrade` |
| `The records were not all moved` | A run stopped after its backup. What moved can be used. `ccst upgrade` goes on with the rest |
| `has format 3, not 4. It moves as it is` | A store from before 4.0.0. After the move follow [the runbook for its ids](pdata-uuid-migration-runbook.md) |
| `its records were moved to ..., and that file is not there` | Somebody removed or moved the file. Put it back, or the copy that the message names |
| `records are in two places` | An older ccst, or a backup that was put back, made a store in the old place again. Look at both files and move the wrong one away |
| `... is gone. It kept an older ccst from ...` | The small file in the old place was removed. `ccst upgrade` makes it again |
| `Your files were not changed: ...` | The sentence says what has to come first |
| `message(s) do not say which kind of recipient they are for` | The name is a project and a repo, or neither. They stay; `ccmsg list` shows them |
| `message(s) do not say which kind their sender is` | Nothing to solve. The sender keeps its name and is shown with `(kind not recorded)` |
| `ccst names rollback: not finished` | Part of it went back. Solve the reason above that line and give the same command again, or `ccst upgrade` to go forward |
| `the backup ... does not hold the same as ...` | The disk or its driver returned something else than was written. No record was changed. Check the disk, then `ccst upgrade` |
| `... holds records again: an older ccst loaded a published dump there` | A sync of 6.x that was under way when its store moved. `ccst upgrade` again. If it says `holds something else`, see there |
| `an older ccst began ... during this run` | The small file there had been removed, and an old program made a store. Look what it holds, move it out of the folder, and run `ccst upgrade` |
| `... is no store of a project: a sync ... left it` | Nothing to solve. Remove the file when no ccst runs, if you like |
| `messages do not have the kind of their recipient` | The first run was in a session without `CLAUDE_SESSION_TOOLS_PROJ_ROOT` or `CLAUDE_SESSION_TOOLS_REPO_ROOT`. `ccst upgrade` in a terminal where they are set |
| `pdata-sync-hourly` or `pdata-verify-all` FAILED with `ccst upgrade` in its text | The job could do nothing, or not all, because records wait (exit 4). `ccst upgrade` |
| A scheduled job is suspended | Its command failed while the records waited. When `ccst upgrade` is done: `ccsched list`, then `ccsched enable <job>` |
| `... had one task list, .... Say whose it is` | Two folders had the same list in 6.x. Close the sessions of both, then give the command for the owner. The other one begins a list of its own |
| `... both hold a task list of ...` | An older `ccd`, or a session that was still open, made the old list again. Sessions use the one with the kind. Look at both, add what is missing in a session, and move the old one away |
| `the old task list of ... keeps its name while ... cannot be read` | Another folder can have the same list, and its root is closed or not there. Give access to it, mount its drive, or correct the variable. Sessions have their tasks until then |
| `this session uses the task list ..., which has the tasks` | A session was open in the folder, and the list with the new name was empty. Close every session there, then start again: the list moves |
| `the task list of ... keeps its old name for now: ...` | The copy or the move failed for the reason given. The session has its tasks. The next start tries again |
| `the task list ... stays: ...` (`ccst names rollback`) | The reason is in the line. Close the session it names, or set the variable of the root with its folder, and give the command again. Or rename the folder below `~/.claude/tasks` yourself |
| From an older ccst: `records.id is declared 'MOVED TO CCST 7'` or `these records moved to ... and need ccst 7` | That program is from before the upgrade. Nothing was lost or written. Use the new version, or go back as above |
| From an older ccmsg: `this ccmsg is older than the message store` | The same. The message was not sent |

## For developers: rehearse it

`python3 scripts/rehearse_upgrade.py` installs 6.14.1 in a temporary folder, makes data, upgrades it to this checkout, compares everything, and runs 6.14.1 against the
result. It uses nothing outside that folder. Check: the last line is `every check passed`. `tests/test_rehearse_upgrade.py` runs it with the other tests.
