## Decisions

- Move, do not rewrite: the procedures, field names and the renderer's input rules are unchanged.
- Generic placeholders stand where the original text gave real examples from specific projects
  (`project-alpha`, `project-bravo`); the instructions they illustrate are unchanged.
- The marker-phrase tests that pinned the old wording of one project example now pin the
  placeholder wording.
- The renderer tests live in the skill's `tests/` folder, as for other bundled skills, and the
  folder is added to `testpaths`.
- No separate adversarial agent review: the change moves existing, already-reviewed text; the
  reviewable parts are the removal of installation-specific wording (checked by the private-term
  check) and the test move.
