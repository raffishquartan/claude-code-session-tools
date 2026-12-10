## Context

A review of the backfill change found `encode_cwd` (`lib/rules.py`) and delete-sessions' `_encode_path` replace only `/` and `.`, while `src/hooks/session_tag.py` documents Claude Code's rule as every non-alphanumeric. Verified: `encode_cwd('/r/evernote_migration')` was `-r-evernote_migration`.

## Decisions

- Fix the shared function and make the one divergent copy call it (one source of truth). `hooks.session_tag.encode_path` is already correct and is pinned to agree by a test; it stays because its contract is tested.
- Patch, not major: no interface changes and no on-disk data becomes unreadable. Claude Code always wrote under the correct key, so only the tools' lookups were wrong. Previously wrong lookups returned nothing, so there is no data written under a wrong key to migrate, except possibly move-session task-list directories created under a mis-encoded key for such projects; those were already unreachable by Claude Code and are left alone.
- ASCII-only classes (`[^a-zA-Z0-9]`) match the documented rule; non-ASCII letters become `-`.

## Adversarial review

- Collisions: two real directories can now encode to one key (`a_b` and `a-b`); that is Claude Code's behaviour, not new, and is why strict-root project names ban underscores.
- Callers needing the old behaviour: none; the only other encoder copy was delete-sessions.
