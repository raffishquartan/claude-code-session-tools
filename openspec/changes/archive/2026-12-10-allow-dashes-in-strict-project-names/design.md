## Context

`validate_strict_project_name` (shared by `ccd` and move-session via `lib/rules.py`) used `^[a-z0-9]+$`. The request raised four points: tag parsing, underscores, encoded-key collisions and docs.

## Decisions

- **Dashes yes, underscores no.** The encoded `~/.claude/projects` key replaces every non-alphanumeric with `-`; allowing both would collide `evernote-migration` with `evernote_migration`. Underscores are also already banned in tags. Chosen by the user.
- **Same shape as the other kebab-case rules** (`^[a-z0-9]+(-[a-z0-9]+)*$`), so no leading, trailing or doubled dashes.
- **No tag parsing is needed.** Every check works from the known project name: `validate_strict_tag_suffix` uses `startswith(project + "-")`, `derive_strict_tag` strips the known `<src>-` and adds `<dst>-`, ccs/ccr match whole tags. The one place that split on the first dash, `ccd`'s typo/missing-prefix prompt, now takes as many terms as the project name has.
- Collision between two strict-root names is impossible by construction: directories are direct children of one root, and the rule admits only one spelling per encoded key.

## Adversarial review findings

- `my` vs `my-app`: a tag `my-app-x` from source project `my` strips only the leading `my-` to `app-x` on a MOVE (stated in the SKILL.md derivation rule); `--rename-tag` overrides. Pinned by a test.
- A typo prompt for sibling projects still compares the leading terms of the current project's length against sibling names of any length; at worst it suggests a prompt it previously skipped. Acceptable for an interactive prompt.
- Existing sessions under previously undashed projects are untouched.

## Review round (PR 202)

- The `ccd` sibling guard now compares each sibling against that sibling's own number of leading tag terms, and a bare near-miss of the project name (no label) is no longer offered as a typo fix. `fullmatch` replaces `match`, so a trailing newline is rejected.
- The encoded-key reasoning refers to Claude Code's encoding (every non-alphanumeric becomes `-`). The repo's own `encode_cwd` and the delete-sessions encoder replace only `/` and `.`, so they compute a different key for names containing `_`; that gap predates this change and is reported separately.
- With roots nested inside each other, `<root>/a-b`, `<root>/a/b` and `<root>/a.b` encode to one key; session cwds must be direct children of a root, so this needs one root inside another, which loose roots already allowed.
- A tag such as `a-b-x` is valid for both `a` and `a-b`; nothing in src infers a project from a tag, so it is only ambiguous to a reader.
