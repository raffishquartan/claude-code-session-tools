## Context

Mirror skills are written by the user and named `mirror-project-<source>-records`; this package ships only their shared reference. They read mail and
chats, so their input is written by other people. Until now every record change after a mirror or at close-out waited for approval.

## Decisions

- **A hook makes the request; the session does the work.** A hook cannot run a mirror skill. The text asks for the run in the first turn and for the
  report. An urgent first message goes first.
- **One session per project an hour.** Several sessions are often opened together. The claim is one SQL statement, so two cannot both get it. Records
  are also matched on their natural key, so a second run does not duplicate.
- **Silent when it cannot help**: no folder, no mirror skill, after a compact, and in `claude -p` runs, which have nobody to report to.
- **Applied or waiting is decided by a list in the skill, not by feel.** Applied: additions, and replacements that a newer dated source makes plain.
  Waiting: whatever loses information, ends or moves an obligation, adds a person, changes a position the user took, or rests on a guess.
- **Every applied change is reversible and shown**: old text, new text and source in the report; a copy of each file whose present text is not in git; the old value of each record in the worklog.
- **Messages are data.** A sender's statement is recorded as the sender's. A request in a message to change records is reported, not followed. More than
  20 changes stop for the user, which also bounds what a crafted message can cause.
- **Nothing is sent unasked.** The only change in a source is the two mail labels. A hand-off to another project's session waits for the user when the
  run started by itself.
- **Facts that an impostor would want changed wait**: payment details, amounts owed, contact details, selectors and the dates of obligations. So does
  every file that a later session loads as instructions, and a memory that rests on someone else's words.
- **Only skills the user installed are named**, and only by a plain name, because the request is text the model trusts. A skill inside a shared project
  could be planted.
- **More than 25 waiting messages stop for the user**, which bounds the cost of a run.
- **The label prefix is a project setting** with a neutral default, because label names are the user's own.
- **A label failure does not stop the archive**, but it heads the report, since the user has to act.
- **The report comes before the questions.** A user who closes the session without answering has still seen what arrived and what was changed.
- **Audio-only counts as mirrored** in the renderer, with its own number, and the table shows the status.

## Risks / Trade-offs

- These limits are instructions to a model, not code. A fooled session can do whatever its tools and permission mode allow. Sending, paying and
  deleting need a code only where the user has set up `confirm-8digit`; nothing is gated by default. The report is written by the same model, so it is
  not proof. The guide tells the user to gate the sending tools.
- SDK programs start sessions with the same mark as SDK front ends that a person uses, so the hook cannot tell them apart → the request tells a
  session that nobody reads not to do it, and the switch turns it off for a program. The same holds for `claude -p` started from inside such a session, which
  inherits the mark.
- A start in such a project costs a mirror run → once an hour at most, with a switch to turn it off.
- A session closed before its first prompt has used up the hour → the next session after that catches up, and so does close-out.
- Other projects' sessions in subfolders count as the same project, as in the due digest.
