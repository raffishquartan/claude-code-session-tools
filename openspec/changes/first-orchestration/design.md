## Context

Read `docs/adr/adr-002-unattended-project-run.md` for what an unattended run may do.

## Decisions

- **D1. No question before the session.** The old question protected against creating a file. The session creates nothing until the user agrees.
- **D2. The untouched default counts as no prompt.** It says nothing about the project. `ccp` compares with the default it ships; for an older default the
  skill's own rule (every field reads `<fill in>`) leads to the same review.
- **D3. An older profile is still refused, with the move to make.** It is a prompt already, in another place.
- **D4. The draft is a separate file that nothing follows.** The run may not write `prompts/orchestration.md`. It drafts before it reads a message, so no
  text of a message is in its context at that point. Project files can quote mail too, so the user still goes through the draft.
- **D5. One draft.** A run writes none while a draft exists, so a review is not overtaken.
- **D6. The draft is moved, not deleted**, into the session's `working/` folder: the user can look at it again.

## Risks

- A session could follow the draft in spite of its instructions. The draft's first line says that nobody has reviewed it.
