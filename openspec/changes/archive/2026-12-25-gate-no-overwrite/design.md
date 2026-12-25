# Design

## Decisions

1. **What counts as recoverable:** the file is tracked and `git status` shows nothing for it.
2. **Session ownership** is kept in the gate's ledger: paths created by a call the gate allowed,
   and the hash of content a `Write` or `Edit` left in a file that was free to replace.
3. **A `Write` with the content already there** is free.
4. **Temporary folders are exempt** (`/tmp`, `$TMPDIR`, the Claude Code temporary root).
5. **The code is bound to the current content** of the files, so a file changed after the offer
   needs a new code.
6. **A file moved or copied to a new name is not the session's own**: it may hold the only copy of
   someone's content.
7. **A file the session created stays free**, as chosen, even if the person edits it later.
8. A new file is recorded before the call runs, so a failed or refused call records it too.
   Confirming afterwards needs a second hook, which is not added here. Copying or moving onto a
   file ends the session's ownership of it.
9. When a `cd` cannot be followed, the targets are tested against every folder the line names.
10. Not seen: a second shell write to a tracked file asks, because the gate does not know what the
   first one left; `tar`, `unzip`, `git stash drop`, and code that computes its paths.
11. **A target worked out when the command runs** is followed only through literal assignments on
   the same line; otherwise it is not seen. Writes made inside programs are not seen.
