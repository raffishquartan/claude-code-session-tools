## Context

See proposal.md. Reads with no `--limit` are already complete.

## Goals / Non-Goals

**Goals:** a cut result is never silent; the newest rows are easy to ask for; standing instructions
that would drop rows are found.

**Non-Goals:** a default cap; changing the default order; next-id allocation or a max-of-field
query; checking
`ccst telemetry query` or `ccs` limits (both are newest first).

## Decisions

1. **Notice on stderr, counted only when needed.** Stdout stays parseable. A count query (same
   filters) runs only when the number of rows returned reaches the limit. For `search` the count
   covers every group, including groups skipped once the limit was reached. The wording depends on
   what is missing: `list`/`query` lose the newest; `search` without `--sort` goes group by group,
   so it loses later rows and whole groups; with `--sort` only the counts are given.
2. **`--newest N`, not `--desc`/`--sort`.** `list` and `query` have no sort flags; one flag covers
   the need. It selects in `(created_at DESC, id DESC)` order and prints the reverse, which is the
   usual `list` order. `created_at` is whole seconds and ids are random, so ties are arbitrary but
   stable. Insertion order is not offered: `rowid` changes on sync (the dump is written in id
   order) and may change on VACUUM; a real sequence would be a format change. Imported records
   carry their source file's time, so among them "newest" means little. `search` already has
   `--sort created_at --desc --limit`.
3. **No notice for `--newest`.** The caller asked for a tail by name.
4. **Values below 1 are rejected** for `list` and `query`, matching `search`. Treated as a bug fix,
   not a breaking change: neither value was documented, and each did something other than what it
   said. Listed under Changed in the CHANGELOG.
5. **Doctor check is static and WARN-only.** It flags `ccst pdata list|query|search` with a literal
   `--limit` from 2 to 9999 (`--limit=N` and argparse abbreviations included) that keeps the oldest
   rows: `list`/`query` always, `search` only without `--sort`. Not flagged, to avoid false alarms:
   - `--limit 1` (an existence or unique-key lookup, as `pm-update-central-files` does);
   - 10000 and above, which is written to mean "everything" and drops nothing in practice. Such a
     cap still counts as fixed; the runtime notice covers the day it bites;
   - placeholders such as `--limit N` or `--limit <n>`;
   - `--newest`, `search --sort`, other commands' `--limit`.
   Rejected: comparing each limit with the group's current row count. Skills use placeholders for
   project and group, and it would only warn once rows were already missing.
6. **Files scanned:** `~/.claude/CLAUDE.md`, `~/.claude/claude-md-specifics/*.md`, every `*.md` in
   the installed skills folder, and for each folder in the projects root: `CLAUDE.md`,
   `.claude/CLAUDE.md` and `.claude/skills/**/*.md`. Folders are walked following links (installed
   skills are links), each real folder once. Unreadable files are reported as WARN. A repository
   test applies the same scan to the bundled skills and README.
   A command is read from `ccst pdata ...` to the closing backtick in an inline code span (which
   may wrap within one paragraph; an unmatched backtick cannot reach past it), otherwise to the end
   of the line with `\` continuations joined, including inside fenced blocks. It ends at the next
   `ccst ` or shell operator.
7. **One result per offending file** (`pdata-fixed-limit:<path>`, listing line numbers), or one OK
   result. This lets `--mute` work per file, which also hides later findings in that file.

## Project-defined sequence fields

Some projects number records in their own field and list a group to find the next number. That is
not covered: it needs a max-of-field query or a stored sequence, a separate backlog item. `--newest`
does not answer it, because the highest number is not necessarily on the newest record. Reading with
no `--limit` remains the way, and the notice and doctor check catch a limit that would break it.

## Risks / Trade-offs

- Prose that quotes a bad command as an example is flagged → mute it.
- Commands outside these files (scripts, scheduled prompts, other repositories) are not found → the
  runtime notice still fires.
- A script that treats any stderr output as failure sees the notice → only when rows are missing.
