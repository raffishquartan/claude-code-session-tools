## Context

`shell_actions` yields a `publish` action for branch pushes, tags, releases and publications alike. `pre_push` guards
protected branches and tags.

## Decisions

- **A separate setting, not an empty branch list.** The protected list still says which branches must not be rewritten
  or deleted.
- **Force and deletion stay gated.** They destroy history on the remote, which "pushing" does not ask for.
- **Unknown stays gated.** A destination computed at run time, refs from input or from remote configuration, `--mirror`,
  `--tags`, `--prune`, refspec patterns, `send-pack`, push aliases and unreadable commands may publish a tag or delete,
  so they keep needing a code.
- **Long options are matched by prefix,** as git reads them. A configured `remote.<name>.push`, a push setting changed
  earlier in the line, a skipped push hook or an unknown folder keeps the code.
- **`--admin` keeps the code** because it passes the server's rules. `gh pr merge --delete-branch` does not: it is the
  ordinary end of a merge and the server refuses to delete a protected branch.
- **The hook decides force from git, not from options:** a protected ref is refused when the local object is all zeros
  (deletion) or the remote object is not an ancestor of the local one.

## Risks

- A tag can be made by publishing through a route not listed; unchanged from today.
- With `free`, a session can put a commit on `main` that triggers a publishing workflow. That is the setting's meaning;
  server-side rules are the control.
