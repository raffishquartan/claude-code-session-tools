## Context

`ccst gc prune` derives orphans from transcripts and gates deletion by age. The residue in question belongs to sessions that still have transcripts, so the orphan rule cannot reach it.

## Decisions

- **Separate verb, not a flag on `gc prune`.** Prune's contract is "orphans only, five stores, age floor in hours"; the sweep is one store, keyed on emptiness and age in days.
- **Emptiness is the safety property.** Only a directory with no entries qualifies and removal is `os.rmdir`, so there is no recursive delete path (the hook and the module docs treat session-env deletion as the highest-scrutiny path).
- **Default 30 days**, matching the manual clean-up that was done before.
- **No transcript note.** Appending to a transcript Claude Code owns risks corrupting it; the dry-run counts and `gc report` are the audit trail.

## Adversarial review findings

- A directory that is empty but belongs to a session running right now: its mtime is recent, so it is "too young"; if it were older, removing it is harmless because the harness does not read it back (it is empty).
- A symlinked entry could point outside; symlinks are skipped before any call.
- Permission errors on a directory count as `failed`, exit 1, and do not stop the sweep (review found the read and stat were outside the guarded block; fixed with a test).
- `--older-than-days nan` made every comparison false and disabled the age gate; NaN and infinity are now rejected in the CLI and the library.
- An empty directory's mtime is its creation or last-entry-change time, not its last use, so a long-lived live session's directory can be swept. Accepted: the directory is empty, and nothing in this repo reads it; if Claude Code needs it, it recreates it (not verified against the harness).
- Only UUID-named children are considered and a symlinked session-env root is not followed, so a wrong `--session-env-dir` cannot sweep an unrelated tree.
