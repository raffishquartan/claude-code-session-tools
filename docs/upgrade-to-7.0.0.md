# Upgrade from 6.x to 7.0.0 or later

Two commands, in your own terminal and not in a Claude Code session:

```sh
uv tool upgrade claude-code-session-tools
ccst upgrade
```

The second one does the rest and asks before it changes anything of yours. Answer its questions; Enter always means "not now". When it ends with `Nothing.`, you
are done. Otherwise `Left to do` has one line for each thing, and you can run `ccst upgrade` again as often as you like: it goes on where it stopped.

Any 6.x can go straight to the newest version. With an older one, follow the major versions in [CHANGELOG.md](../CHANGELOG.md) first. Installed from a clone of the
repository: `uv tool install --reinstall <clone>` instead of the first command. To look first: `ccst upgrade --dry-run`.

7.0.0 wants to know of every name whether it is a project or a repo: `project:<name>` or `repo:<name>`. So it keeps records and messages in another form, and refuses
names without their kind.

## What is done, and by whom

| What | Done by |
| --- | --- |
| Skills, hooks and the managed sections of `CLAUDE.md` | the first `ccst` command after the installation |
| A backup, and the move of record stores: `project-db/<name>.db` becomes `project-db/projects/<name>.db` | the first `ccst`, `ccp`, `ccd` or `ccr`, or `ccst upgrade` |
| Recipient and sender of messages, mutes of `ccst doctor` for one project | the same |
| Scheduled jobs that were suspended because the records waited | `ccst upgrade` turns them on again |
| Names in your `CLAUDE.md` files, prompts and skills | `ccst upgrade`, after one yes for all of them |
| Names in your global `~/.claude/CLAUDE.md`, in files it imports, and in copies of them | `ccst upgrade`, after a yes for each file |
| Names in scheduled jobs | `ccst upgrade`, after a yes for each job |
| A task list that a project and a repo of one name shared | `ccst upgrade`, after you say whose it is |
| Other task lists: `~/.claude/tasks/<name>` becomes `project--<name>` or `repo--<name>` there | the next `ccd` or `ccr` in that folder, when no session is open there |
| Approval of 8-digit codes from your phone | optional: `ccst upgrade` offers it. See [the guide](approve-from-your-phone.md) |

A copy is kept of everything that is changed. Records, their ids, published dumps and message folders do not change, so a machine that still has 6.x goes on sharing them.

A message only gets `project:` or `repo:` before the names that it has. Where the kind is not certain, the name stays and a sender is shown as
`<name> (kind not recorded)`. That can be a name that both a project and a repo have, or neither, such as the one of a subfolder that a message was sent from. To answer such a message, send to its session:
`ccmsg read <id>` shows it as `from_uuid`, for `ccmsg send --to-session <from_uuid>`.

You need not close your sessions or pause a job. A command that runs in an old version at that moment writes before its store moves, and is copied, or gets an error. A
sync and the move wait for each other.

## What is left for you

| What | Why no program does it |
| --- | --- |
| A name that is both a project and a repo, in a command that takes both (`ccmsg send --to-project`) | only you know which one is meant |
| A name that no project or repo has, or only a repo where a project is needed | the right name is not known |
| `<name>` or `$NAME` in place of a name | what is filled in must start with `project:` or `repo:` |
| A second, older `ccst` on your PATH | it is another installation of yours |
| Two stores or two task lists for one name | somebody has to look which is right |
| Files that are not looked for: `.claude/commands`, `.claude/agents`, `.claude/rules`, scripts | name them: `ccst names rewrite <file>` |
| The two root variables in your shell profile, when you have both kinds of folder | `CLAUDE_SESSION_TOOLS_PROJ_ROOT` and `CLAUDE_SESSION_TOOLS_REPO_ROOT`: a shared task list is only seen as shared when both are set |
| Removing the backups | see [Later](#later) |

A FAIL of `ccst doctor` counts as left to do too, also one that has nothing to do with the upgrade. Names that are perhaps in no command, for example in a comment, are shown
and do not count.

In a session, a job or a pipe `ccst upgrade` asks nothing. It moves the records, shows the changes and lists them as left. `ccst upgrade --write-texts` changes your
instruction files without a question, but never the global `CLAUDE.md` or a job.

## If you want to go step by step

| Step | Do | Check |
| --- | --- | --- |
| 1 | `ccst --version` and `ccst doctor` | 6.0.0 or later. Solve what FAILs |
| 2 | Let unattended runs end: `ccp status project:<name>` (6.22.0 or later; before 6.24.0 without `project:`), or `ccp stop ...` | none is `running`. The upgrade refuses while there is one |
| 3 | Install, as above | `ccst --version` says 7.0.0 or later. Nothing moved yet, but the next `ccst`, `ccp`, `ccd` or `ccr` moves the records, also one that a session or a job starts |
| 4 | `ccst upgrade --dry-run` | no line starts with `In the way of 7.0.0`; else see [Errors](#errors). Each change of a file is the word `project:` or `repo:` and nothing else |
| 5 | `ccst upgrade` | it names the backup, and as many stores as `ccst projects list` shows with records. When another command moved them before, it says `in the form of 7.0.0 already` |
| 6 | Close the sessions of a project once, then start with `ccd` or `ccr` | it prints `the task list of project:<name> is now ...` with the place of a copy, and the session lists its tasks |

If a file is shared with another machine, that machine needs 6.24.0 or later before you say yes: an older one takes `project:<name>` for the name of a new project.

To take a change back, use the command that `ccst upgrade` printed beside it: `ccst names rewrite --undo <time>` for files, `ccsched edit ...` for a job.

## Later

The backup is in `~/.local/share/claude/project-db/migration-backups/names-7.0.0-<time>/`, with a list of its content in `manifest.json`. A run that was
interrupted leaves one of its own, whose name ends with `.unfinished` when it was not complete; `ccst upgrade` says how many there are. Nothing removes them. Remove them when
you have worked with 7.0.0 for some weeks. The copies of task lists are beside it, in `task-lists/`; those of files and job commands are in
`~/.local/share/claude/migration-backups/`. Leave the small `.db` files directly in `project-db/`: each keeps an older ccst from beginning an empty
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
| A scheduled job is suspended | Its command failed while the records waited. `ccst upgrade` turns it on again. One that failed for another reason stays: `ccsched enable <job>` |
| `... had one task list, .... Say whose it is` | Two folders had the same list in 6.x. Close the sessions of both, then run `ccst upgrade` in a terminal and give the number of the owner, or give the command in the line. The other one begins a list of its own |
| `The task list stays as it is: a session is open in ...` | Close it, and run `ccst upgrade` again |
| `The job ... was not changed: ...` | Somebody edited the job meanwhile. Run `ccst upgrade` again |
| `... both hold a task list of ...` | An older `ccd`, or a session that was still open, made the old list again. Sessions use the one with the kind. Look at both, add what is missing in a session, and move the old one away |
| `the old task list of ... keeps its name while ... cannot be read` | Another folder can have the same list, and its root is closed or not there. Give access to it, mount its drive, or correct the variable. Sessions have their tasks until then |
| `this session uses the task list ..., which has the tasks` | A session was open in the folder, and the list with the new name was empty. Close every session there, then start again: the list moves |
| `the task list of ... keeps its old name for now: ...` | The copy or the move failed for the reason given. The session has its tasks. The next start tries again |
| `the task list ... stays: ...` (`ccst names rollback`) | The reason is in the line. Close the session it names, or set the variable of the root with its folder, and give the command again. Or rename the folder below `~/.claude/tasks` yourself |
| From an older ccst: `records.id is declared 'MOVED TO CCST 7'` or `these records moved to ... and need ccst 7` | That program is from before the upgrade. Nothing was lost or written. Use the new version, or go back as above |
| From an older ccmsg: `this ccmsg is older than the message store` | The same. The message was not sent |

## For developers: rehearse it

`python3 scripts/rehearse_upgrade.py` installs 6.14.1 in a temporary folder, makes data, upgrades it to this checkout, compares everything, and runs 6.14.1 against the
result. It answers the questions of `ccst upgrade` in a terminal of its own. It uses nothing outside that folder. Check: the last line is `every check passed`. `tests/test_rehearse_upgrade.py` runs it with the other tests.
