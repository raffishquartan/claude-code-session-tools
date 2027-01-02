## Context

`ccst upgrade` moved the records, changed most files after one yes, and listed the rest. The list held things that a program can do once the user agrees.

## Goals / Non-Goals

**Goals:** after the installation, one command and answers to questions. Nothing of the user's changes without an answer. A session cannot use any of it to
choose whom the gate believes.

**Non-Goals:** deciding what only the user knows; installing or starting an approval service; removing backups.

## Decisions

**1. No pause of `pdata-sync-hourly`.** Every process that starts after the installation is 7.x. Its loading of a published dump and the move take the same
lock (`lib/pdata/move_lock.py`), its publishing reads a store that it can only open in one place, and the job itself can be the first command that moves the
records. A sync of 6.x that was under way at the installation is not stopped by disabling the job; the marker in the old store and the comparison after the
move handle that. A pause would only add a way to leave the job off after a crash. What a waiting store did cause is a suspended job, and that is undone:
only when the last failure names `ccst upgrade`.

**2. One question for each file of the global `CLAUDE.md`.** ccst did not edit it at all, because it is the user's own text and is often a copy that a sync puts
back. Both hold no longer when the user has seen the two lines and says yes. Copies get their own question, so that the next sync does not bring the old line
back. `ccst names rewrite` and `--write-texts` are used by sessions, so they stay as they were.

**3. Why skills were left.** The mark `<!-- CCST:... START -->` anywhere in a file made it a copy of the global file. A skill about that block quotes it. Files
below a folder `skills` are now judged by their content only when it equals a global file. Second, a name in both roots was never certain. In a command that
takes only projects it always meant the project.

**4. Jobs.** The reader of commands gives the place of each name in the arguments, and the same rule as for files decides. Records without a folder count too: a
job can only have meant them. The job is replaced only if nobody edited it since it was read. The old commands are kept in a file, and the command that takes
the change back is printed.

**5. Who answers.** `isatty` is not enough: a session can make a terminal (`script`, `expect`, `tmux`) and answer itself. For files, jobs and lists the questions
are not asked when `CLAUDECODE` is set. What a session could gain by going round that is the change it could also make by editing the file. For the phone setup it
could gain the gate, so there are several layers:
- the setup also refuses when Claude Code is among its ancestors, read from `/bin/ps` because a session sets `PATH`, and when that cannot be told;
- it refuses in an SSH session, by variable or by ancestor: a session can log in to its own machine, and is no ancestor there;
- it uses the home folder of the account and refuses another `HOME`;
- the gate's `gate-config` kind asks for a code for every program that does more than read and has the setup or `ccst upgrade` in its arguments or input. A list of programs
  that make a terminal would never be complete; `ccst upgrade` by itself stays free, as it offers nothing below Claude Code.

**6. The settings file is changed in place.** It can hold keys of other services, so it is not parsed and written anew, and only the variables that change are
shown. The result is parsed and compared with what was wanted before it is written.

**7. `gate-config` is part of the same change.** Without it a session can put in its own key, and `ccst doctor` WARNs. The user sees it in the change.

**8. The test request.** A random code, reference and identifier, which belong to no offer. Nothing is kept in `gate.db`, so the answer can approve nothing. Both
yes and no prove that the address, token, phone and key work.

**9. Optional.** The offer comes last before the health check, says that it needs a service of the user's own, and never counts as left to do. Enter asks again at the
next `ccst upgrade`; `n` does not.

## What remains open

- A session that starts a process outside its own tree, by a way that the gate does not read (a Python script in a file), could answer the questions. By the same way
  it could write the settings file directly; the phone guide says so. Managed settings are the firm answer.
- Nothing is changed for a name in both roots in a command that takes both, for a placeholder, or for text that may be no command.
