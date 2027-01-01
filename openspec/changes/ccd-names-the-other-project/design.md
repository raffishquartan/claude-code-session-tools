## Context

`maybe_correct_tag` offers to add the project's name, except when the tag's first terms are at most one letter away from the name of another
project. The tag then reaches `check_session_init`, which gives the general error.

## Decisions

- **One rule decides both.** `rules.other_project_named` replaces the test inside `maybe_correct_tag`, so whenever the offer is skipped the
  error explains why.
- **The closest name wins, then the longest**, so `photo-archive-x` names `photo-archive` and not `photo`.
- **Only folders with a valid project name count.** Until now any folder beside the project could stop the offer.
- **The general error stays** for a tag that names no other project, and for the project's own name without a label.
- **No prompt.** Starting here with that label and changing project are both likely, so the message gives both.

## Risks / Trade-offs

- A label that happens to be one letter from a project's name is refused, as before → the message has the command to run.
