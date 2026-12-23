## Decisions

- **Reuse the git rule type.** Each git refusal is one more `GitDeletion`, so wrappers, nested shells, `git -C`,
  `submodule foreach`, `-c` aliases that run git, inline Python and unreadable lines are covered as for remote
  branch deletion. All git rules share one scan of the line, so the hook is no slower.
- **A worktree must be named by an absolute path to count as temporary.** git also accepts the last part of a
  worktree's path, so `x` run from `/tmp` can name a worktree anywhere. The other conditions are those of any
  delete: nothing unreadable, linked or moved in the line. Creating, listing, pruning, committing and pushing in
  the same line are fine. `git clean` gives no such allowance, because it cannot say which files it removes.
- **A `+` refspec counts even beside `--force-with-lease`**, because git then forces that ref regardless.
- **`--dry-run` does not exempt a forced push**, as it does not exempt a remote branch deletion.
- **GraphQL text is read, not parsed.** Comments, argument strings and the operation's name are removed, then a
  field `delete...(` in a text holding `mutation` counts. The query is taken from the `query` field, also the
  source of a substitution in it (`"$(cat <<'EOF' ...)"`), and from spelled-out input when `--input -` or
  `query=@-` reads it. Other fields are not the query. Files are not opened.
- **A mention in a line the hook cannot read** counts only when the subcommand directly follows git and its
  options. A commit message that talks about pushes and force does not count; one that writes out
  `git push --force` does, as it already did for `git branch -D`. Splitting the line avoids it.
