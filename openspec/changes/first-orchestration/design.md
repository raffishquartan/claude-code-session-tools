## Context

Read `docs/adr/adr-002-unattended-project-run.md` for what an unattended run may do.

## Decisions

- **D1. No question before the session.** The old question protected against creating a file. The session creates nothing until the user agrees.
- **D2. The untouched default counts as no prompt.** It says nothing about the project. `ccp` compares with the default it ships; for an older default the
  skill's own rule (every field reads `<fill in>`) leads to the same review.
  A run has no such skill, so after an update of the default it can take an untouched one for the project's own prompt: no draft then, and no harm.
- **D3. An older profile is a prompt already, in another place.** Without a prompt file `ccp` still refuses, with the move to make. Beside an untouched
  default the skill picks it up, as before. A run is told where it is.
- **D4. The draft is a separate file that nothing follows.** The run may not write `prompts/orchestration.md`, and may write the
  draft only when it was asked for one. Its prompt says to draft before reading a message. Nothing enforces that order, and project files can quote mail
  too, so the user goes through each rule with its source.
- **D5. One draft.** A run writes none while a draft exists, so a review is not overtaken.
- **D6. The draft is moved, not deleted**, into the session's `working/` folder: the user can look at it again.

## Risks

- A session could follow the draft in spite of its instructions. The draft's first line says that nobody has reviewed it.
