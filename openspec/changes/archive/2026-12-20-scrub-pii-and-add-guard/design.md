## Context

The check must run in CI, which cannot hold the private terms: listing them would publish them.

## Decisions

- Standard library only, in `scripts/`, so hooks and CI run it without installing the package and it
  never ships in the wheel.
- Allowlist by shape (placeholder users, reserved domains and number ranges), not by file or line, so
  new dummy examples need no edits to the check.
- Personal names cannot be recognised by pattern; only the private list catches them.
- The check scans tracked file contents and paths. Commit messages and hooks belong to the next change.

## Risks / Trade-offs

- A new dummy user outside the placeholder set fails the check: the message lists the accepted ones.
- Binary files are skipped.

## Placeholder mapping

The user is "the user" in prose and `Alex` in examples; private projects are `project-alpha`,
`project-bravo`, `project-charlie` (short forms where a test depends on length); home users are `alice`.

## Review outcomes

- CI detects after publication; it does not prevent. Git hooks in the next change prevent. The release
  workflow also runs the check before publishing.
- Case-sensitive entries use `(?-i:...)`, for names that are also ordinary words.
- A duplicate-skill pair naming a private project is removed, so that one pair is no longer detected.
- Passages that identify a person without naming them are rewritten as neutral examples.
- History needs commit messages, paths and tags rewritten too; that is the separate rewrite step.
- `jane.doe` is an allowed placeholder: existing scenarios test the dot.
