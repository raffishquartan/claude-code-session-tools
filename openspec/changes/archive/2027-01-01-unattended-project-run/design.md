## Context

See the proposal for the need, and `docs/adr/adr-002-unattended-project-run.md` for the threat model.

## Goals / Non-Goals

**Goals:** one command for programs, a run that can do no more than its rules say, an outcome per message that can be trusted.

**Non-Goals:** waking a run when a message arrives (the program that sends the message starts it), mirroring correspondence in a run (it needs
tools that read outside services), a notification when a run ends, runs for repositories outside the projects root.

## Decisions

- **D1. No settings of the user.** `--setting-sources ""` leaves out user, project and local settings, so no allow rule or hook widens a run. Their deny
  and ask rules are copied in as deny rules. Settings that cannot be read stop the start.
- **D2. Arguments are checked in the commands.** A permission rule matches the text of a command line, and a later option can undo an earlier one
  (`--project a --project b`). `ccmsg` and `ccst pdata` know from `CCST_RUN_ID` that a run calls them, and check what they parsed. An
  assignment in front of a command does not match a rule, so a run cannot drop the variable.
- **D3. `ccmsg send --body-file` is limited to the run's session folder.** The command, not the file tools, reads that file, so the rules on reading do not
  cover it. The project can hold a `.env`; the session folder holds what the run wrote.
- **D3a. A hook of the run refuses every other shell command.** Claude Code lets read-only commands through without a rule, and its deny rules miss
  `cat ./.e*` and `grep -r`. Found by the hostile check.
- **D3b. The same hook checks every file.** Path rules compare text, so letter case, links and imports of `CLAUDE.md` are left to chance. The hook looks at
  the real place. The rules stay as a second layer. It runs with `python -I`, as its working folder is the project, where a run can write modules.
- **D3c. All hidden files are closed for writing.** Most files that programs start by themselves are hidden, and new ones appear. A list would be behind.
- **D4. A supervisor process per run.** The caller gets its answer at once; the supervisor holds the time limit, ends the whole process group and
  records the end. If it dies, the next look at the project ends Claude Code and records the run as lost. Signals only set a flag, so that none can
  arrive between starting Claude Code and knowing its process.
- **D5. Outcomes come from the store.** A message counts as done when it was claimed. The run's own word adds only the note.
- **D6. Each message gets two tries at most.** One with a question goes to no further run; the user's next session lists it.
- **D7. Messages from a run are announced, not processed, and no run takes them.** A session of the project would otherwise act on them as if the user had
  asked, with the user's rights, and one fooled run could give orders to the next, in any project.
- **D8. The prompt holds ids only.** Subjects and bodies reach the session as tool results, never as its prompt.
- **D9. The subscription login only.** API keys are taken out of the environment, as in the self-improvement review.

## Risks / Trade-offs

- The rules depend on Claude Code's own matching. `scripts/eval_unattended_run.py` checks them against the real program.
- Secrets are a list, so one kept in an unusual place can be read. It has no way out of the machine except to the model provider.
- A run cannot do work that needs a shell, such as tests. Such a message stays open.
- An open session that already works on a message, without having claimed it, and a run can both handle it. `ccmsg` has no mark for "being worked on".
- `ccst pdata` loads the dump of a synced project folder as SQL. A run cannot write that folder; that other writers of it are trusted is older than this
  change and not changed here.
