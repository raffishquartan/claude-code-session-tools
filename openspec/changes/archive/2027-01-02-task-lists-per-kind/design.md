## Context

Claude Code keeps a list in `~/.claude/tasks/<id>/`, one file per task. `ccd` and `ccr` set the id in `CLAUDE_CODE_TASK_LIST_ID`. Claude Code seems to replace some
characters of the id in the folder's name. Which ones is not known for certain, and it cannot be tried without a session, so nothing here depends on it.

## Decisions

**At the next start, not in the migration.** A session keeps its id as long as it runs. Only a start in the folder can know that no other session uses the list.

**Two dashes, and only letters, digits and dashes.** `repo-alpha` can be the old id of a project of that name. Any other character, `_` included, gives a hash of the
name at the end: then `a.b`, `a_b` and `a-b` have lists of their own whatever Claude Code replaces. The old folder is looked for under the name itself and under
both ways to replace characters.

**The new folder is the mark.** The start makes it also when there was no old list. Without it, a second start beside an open session could not tell whether that
session has the old or the new id, and the two would part.

| New folder | Old folder | Session open here | Start uses |
| --- | --- | --- | --- |
| has files | any | any | the new one; when the old one has files too, both paths are reported |
| missing or empty | used by another folder too | any | the old one |
| empty | has files | yes | the old one; both paths are reported |
| empty | missing or empty | yes | the new one |
| missing | any | yes | the old one; the next start moves it |
| empty | missing | no | the new one |
| missing or empty | there | no | copy, rename to the new name, then the new one |
| missing | missing | no | makes the new one |

**Never an empty list while the tasks are in the old one.** In the third row the open session can have either id. The old one is the only one with
tasks, so the start takes it and says so. If the open session has the new id, the two part until every session there is closed; that is told, an empty list would not be.

**The session that runs the command counts.** `pgrep` of macOS leaves out its own ancestors, so `ccd` or `ccst names rollback` given in a session did not see that
session. Both ask for the ancestors now. It is an option of the check and not its default: the pdata-sync hook runs below its own session, cannot always name it
on macOS, and would find every project in use.

**A root that is set and cannot be read** can hold a folder with the same list. The list waits, stderr gives the reason, and `ccst upgrade` counts it as left to do.

**No check in `ccst doctor`.** A list with its old name can be read by 7.0.0: the session gets its old id. So nothing is lost or hidden while it waits, and a FAIL
would be wrong. `ccst upgrade` names the lists that wait; `ccst names check` names those that need the user.

`rename` is one step and replaces only an empty folder, so a list is never in two places and never overwritten. When two starts race, the second finds the new folder.

**No link from the old name to the new one.** Whether Claude Code follows one could not be shown without a session. The cost: a session that the check
did not see, or an older `ccd`, makes the old folder again. The next start says so and names both paths. Nothing is merged: two lists number their tasks alike.

**A failure never stops a session.** When the copy or the rename fails, the session gets the list where it is, and the reason is printed.

**The copy** is in `project-db/migration-backups/task-lists/<new id>/<time>/<old folder name>`. It also tells the way back what the folder was called.

**The way back** renames and overwrites nothing. A list whose old name is in use, which two lists would get, whose session is open, or whose folder is unknown stays,
and is named. Afterwards, and with `CCST_NO_AUTO_SYNC=1`, 7.0.0 moves no list, and uses the old one unless only the new one has files.

## Risks

- A session in a folder whose process is not called `claude` is not seen. It makes the old folder again, which is reported.
- With the variable of one root not set, a list that was shared with a folder of that root counts as not shared and moves. The copy stays. The upgrade guide
  says to set both first. A user with one root only is no error, so the start cannot refuse.
- A folder that is itself called `project--alpha` had, in 6.x, the id that `project:alpha` has now. Its start does not take the list of `alpha`. A start in
  `alpha` does take a list of 6.x of that folder, since nothing tells the two apart. Not handled.
