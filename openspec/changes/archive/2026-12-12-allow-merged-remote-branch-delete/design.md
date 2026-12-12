## Context

The hook sees only the command text and the payload's `cwd`. Its registered timeout is 5 seconds,
and a hook killed by that timeout does not block the command.

## Decisions

- **Recognise the allowed command with one full-string regex**, not the shell parser. Anything the
  regex does not describe exactly (compound commands, substitutions, quotes, env assignments,
  `git -C`, extra flags or refs) stays blocked. The existing detector is unchanged.
- **The `:<branch>` form stays blocked** even for merged branches: one permitted shape is enough.
- **Ask about the repository the push targets**: `git remote get-url --push --all <remote>` in the
  payload's `cwd` must give exactly one github.com URL, whose owner and name go into the query.
  `gh`'s own repository guess could name a different repository (for example a fork's upstream).
- **One `gh api graphql` query** returns whether the repository is a fork, the default branch, the
  branch tip, the PRs with the branch as head and the open PRs with it as base. One network round
  trip fits the time budget where `gh pr list` plus `gh repo view` plus `git ls-remote` would not.
- **Stricter than "a merged PR exists"**: the branch tip must equal the merged PR's head commit
  (commits pushed after the merge are not merged); PRs from forks do not count; an open PR into the
  branch blocks (deleting a base branch closes its child PR); a second page of PRs blocks.
- **The merged PR's base must be the default branch.** A PR merged into another branch (a stack
  whose lower PR was closed) can be the only copy of the work.
- **Fork repositories are blocked**: a fork's branch can have an open PR upstream that a query of
  the fork cannot see.
- **git and gh get no stdin and no prompts**, so neither can sit waiting out the deadline.
- **Own deadlines below the hook timeout** (git 1s, gh 3s), so a slow check blocks instead of
  being killed and ignored. A test pins their sum below the registered timeout.

## Risks

- A commit pushed to the branch between the check and the deletion is lost from the remote; the
  window is the hook's run time and the pusher still holds the commit.
- Shell configuration that redefines `git` is outside what the hook can see.
- The hook asks `git` in the payload's `cwd`, taken to be where the command will run (the same
  assumption the delete rules make when resolving paths).
- A long-lived branch whose tip was merged and has no open PR (a release branch, say) can be
  deleted. Branch protection on GitHub is what keeps such a branch.
- An open PR in another repository (a fork of this one) with this branch as its head is closed by
  the deletion; a query of this repository cannot see it.
- The git and gh deadlines leave about 1s of the hook timeout for interpreter start-up and the
  earlier rules (measured well under 0.1s).
- The rule 14 detector already misses some spellings (quoted `"--delete"`, a subshell, a push on a
  later line after another command), and does not treat `+:<branch>`, `git push --prune` or
  `git push --mirror` as deletions at all. Unchanged here; fixing the detector is a separate change.

## Non-goals

Non-GitHub remotes, SSH host aliases, and other URL spellings (a user in an https URL, an
explicit ssh port, a differently cased host): all stay blocked.
