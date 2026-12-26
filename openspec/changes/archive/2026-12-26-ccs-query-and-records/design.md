## Decisions

- **Flags on `ccs`, not a new command or a set of piped tools.** They reuse the scope and date flags people already know, and one process can
  skip reading a transcript that an earlier term has ruled out.
- **`--where` is its own flag.** A plain query stays plain text, so a name that contains `AND` or a colon still works.
- **Operators in capitals only.** `and` and `not` are ordinary words in session names.
- **`OR` binds loosest, then `AND`, then `NOT`.** Two terms side by side mean `AND`.
- **Terms are case-sensitive and match text, not patterns,** as the other `ccs` searches do.
- **A record is a session folder,** as in every other `ccs` mode. `sessions.db` can hold several rows for one folder: forks, and rows whose
  transcript does not exist (on one machine 1619 of 2301 rows). One record per row would mostly print empty records, and `X` and `NOT X`
  could both list the same folder.
- **What is counted is distinct ids.** Forks repeat the ids of the part they share, so messages, replies and tool calls count once, within a
  session and within a group.
- **A message is text the user typed to Claude.** Commands with `/` or `!`, their output, task notifications and interruption marks are not
  counted. A message typed while Claude is working is stored as an attachment and is counted.
- **`--emptiness` keeps its own, wider rule,** shared with `delete-sessions`. Sessions it calls empty may be deleted, so in doubt a session is
  not empty: every transcript of a fork is read, and a user line that cannot be understood counts as a message.
- **An unknown count matches no comparison,** `!=` included, since nothing is known about it. `NOT msgs:>0` does include such sessions.
- **Only the session's own transcript is counted.** Subagent transcripts are separate files; adding them would mix two meanings of "messages".
  The README says so.
- **Nothing is stored.** The figures are read from the transcript each time, so they cannot be out of date. Cheap terms run first, and a
  transcript is read only when a term or the output needs it.
- **`content:` searches the raw transcript first,** which is fast, then confirms a hit in the decoded message. Every line also names the
  working folder, the branch and its fields, so a raw match alone would list every session of a project whose folder contains the word.
- **Likely slips are errors:** `msgs>10`, and a quote that touches a word. A lower-case `or` is legal, so it gets a hint when nothing is found.
- **Groups come most sessions first.** `--order-by` and `--sort` are refused with `--group-by` rather than ignored.
