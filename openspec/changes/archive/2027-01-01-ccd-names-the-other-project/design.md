## Context

`maybe_correct_tag` offers to add the project's name, except when the tag's first terms are at most one letter away from the name of another
project. The tag then reaches `check_session_init`, which gives the general error.

## Decisions

- **One rule decides both.** `rules.other_project_named` replaces the test inside `maybe_correct_tag`, so whenever the offer is skipped the
  error explains why.
- **The closest name wins, then the longest**, so `photo-archive-x` names `photo-archive` and not `photo`.
- **Only folders with a valid project name count.** Until now any folder beside the project could stop the offer.
- **The general error stays** for a tag that names no other project, and for the project's own name without a label.
- **No prompt.** Starting here with that label and changing project are both likely, so the message gives both. It
  names the tag and not a command, because `ccdapi`, `ccst orch` and the `move-session` skill show it too.
- **An exact name wins over the typo prompt.** With `home` and `hope` side by side, `hope-server` in `home` means `hope`.

## Risks / Trade-offs

- A label that happens to be one letter from a project's name is refused, as before → the message has the tag to use.
- A projects folder that can be entered but not listed ends in a traceback, as the prompt already did → not handled; such a folder
  breaks most of `ccd`.
