# Personal-details guard

This repository is public. `scripts/check_pii.py` rejects personal details (home-directory paths,
email addresses, UK mobile numbers, and any term from a private list kept outside the repository),
and `scripts/pii_hooks.py` installs git hooks that run it on every commit and push. The rules on
what counts as a personal detail and which placeholders to use are in `.claude/CLAUDE.md`.

Both scripts use only the Python standard library and need `python3` (3.9 or later) on `PATH`.

## Setup

### 1. Optional: create a private term list

Contributors without one can skip this step; the hooks then check the general patterns only.

One regular expression per line, matched without regard to case; `#` starts a comment. Use
`(?-i:...)` for a name that is also an ordinary word, and `\b` for word boundaries:

```text
# ~/.config/ccst/pii-terms
\bzebedee\b
project-codename
```

Keep it at `~/.config/ccst/pii-terms`, or anywhere else with `CCST_PII_TERMS_FILE` pointing at it.
Never commit it.

Check: `python3 scripts/check_pii.py --require-terms` prints `private term list: N entries` with N
above zero and exits 0.

### 2. Install the hooks

```sh
python3 scripts/pii_hooks.py install
```

This writes one shim for each git hook into `~/.config/ccst/git-hooks`, copies
`scripts/check_pii.py` beside them, and sets this repository's `core.hooksPath` to the literal
`~/.config/ccst/git-hooks`. git expands the `~` each time it runs a hook, so every worktree uses the
shims and the clone can be moved or renamed. The folder is per user and shared by every clone that
installs it. When a private list loaded, install also sets `ccst.piiRequireTerms=true`, so the hooks
fail if the list later goes missing. A failed `git config` write makes install exit 1.

Check: `python3 scripts/pii_hooks.py status` ends with `installed` and exits 0.

Rerun `install` after pulling a change to `scripts/check_pii.py` or `scripts/pii_hooks.py`;
`status` reports the installed copy or a shim as `stale` until you do.

### 3. Confirm your own hooks still run

A repository `core.hooksPath` replaces any global one and `.git/hooks`, so each installed hook
first runs the hook of the same name that git would otherwise have run: from the global
`core.hooksPath` (include and `includeIf` files followed), else the system one, else `.git/hooks`.
It passes the same arguments, input and output, and stops if that hook fails. There is a shim for
every hook git looks up by name (`pre-commit`, `pre-merge-commit`, `prepare-commit-msg`,
`commit-msg`, `post-commit`, `post-checkout`, `post-merge`, `pre-rebase`, `pre-push`,
`reference-transaction`, `post-rewrite`, the `applypatch` and server-side hooks, and the rest of
githooks(5)), so tools such as git-lfs keep working. Two are left out because a hook file changes
git's behaviour merely by existing: `push-to-checkout` and `proc-receive`. While the hooks are
installed, a `push-to-checkout` or `proc-receive` in your hooks folder does not run.

Check: the `chained hooks folder` line of `status` names your global hooks folder (or `.git/hooks`)
and lists the hooks found there; no `warning: not chained` line appears.

### 4. Confirm the hooks block

```sh
printf 'mail someone@%s\n' mailprovider.com > guard-test.md
git add guard-test.md
git commit -m "guard test"        # must fail, reporting guard-test.md:1: email
git rm -q --cached guard-test.md
```

Check: the commit fails and nothing was committed. Then delete `guard-test.md`.

## Private skill names

`tests/test_shipped_skill_references.py` fails a shipped skill that names a skill from outside the
package. Names private to one setup are listed, one per line, in `~/.config/ccst/outside-skills`
(or the file named by `CCST_OUTSIDE_SKILLS_FILE`), outside the repository. Without the file, only
the form-based checks and the public names apply.

Check: add a name a shipped skill does contain to the file, run that test, see it fail, then take
the name out again.

## What each hook checks

| Hook | Checks | Does not check |
|---|---|---|
| pre-commit, pre-merge-commit | added lines of the staged diff, names of staged added or changed files | the working tree, removed lines, deleted files |
| commit-msg | the message lines git keeps: comment lines and everything from a scissors line down are skipped when `commit.cleanup` is unset, `default`, `strip` or `scissors` and `core.commentChar` is not `auto`; otherwise every line | comment lines that `git commit -m` or `-F` keeps (pre-push checks them) |
| pre-push | for each pushed ref: every commit not yet on that remote (added lines against the first parent, added file names, the message as stored, author and committer), local and remote ref names, annotated tags (message and tagger), and every file name and file of a blob or tree a tag points at | ref deletions, removed lines, the remote URL |

Diffs are read as text whatever `.gitattributes` says (`-diff`, `binary`, a `diff` driver), with
textconv and external diff tools off. A file whose added content contains a NUL byte is skipped as
binary, like file mode, so metadata in images and PDFs and text saved as UTF-16 (which is full of
NUL bytes) are not checked.

Author, committer and tagger names and emails are checked against the private term list only. An
approved address, such as a forge no-reply address (`<id>+<user>@users.noreply.github.com`), is not
checked, even when it holds a listed term. Commit with a no-reply address in this repository:
`git config user.email <id>+<user>@users.noreply.github.com`.

No hook scans the clone's own location, the hook files or git's temporary files, so a private
term in a folder name never causes a finding. A first push to a remote with no remote-tracking
branches scans every commit being published.

The check runs from the checkout being committed or pushed, so a checked-out pull request branch
runs its own `scripts/check_pii.py`. A checkout without the script (a branch from before the guard)
runs the copy installed beside the shims instead; if that copy is missing too, the hook fails.

None of them checks anything done with the hooks bypassed (`--no-verify`, `-c core.hooksPath=`);
the rules forbid bypassing. CI and the release workflow run the general patterns over the whole tree
but have no private list.

### Limits

- `core.hooksPath` names a folder outside the clone. If `~/.config/ccst/git-hooks` is deleted, or the
  clone is restored on a machine that does not have it, git silently runs no hook at all, including
  your own global hooks: git does not report a hooks path that does not exist, and nothing in the
  clone can run to say so. `status` reports it (`not pointing at an existing ...`); run `install`
  again after restoring a clone or moving to another machine. With CCST's `hooks-path-warning`
  hook installed, Claude Code sessions also warn (see the README, "Missing git hooks folder"),
  and so does `ccst doctor`; a commit or push you make outside Claude Code gets no warning.
- The private term list cannot catch a name it does not hold; see `.claude/CLAUDE.md`.

## Uninstalling

```sh
python3 scripts/pii_hooks.py uninstall
```

Removes the repository `core.hooksPath` and `ccst.piiRequireTerms`; your own global hooks then
apply directly again. `~/.config/ccst/git-hooks` stays, because other clones may use it; delete it
by hand once no clone's `core.hooksPath` names it.

## Errors and fixes

| Message | Cause | Fix |
|---|---|---|
| `<file>:<line>: email` / `home-path` / `mobile` | a real-looking detail in content | replace it with a placeholder from `.claude/CLAUDE.md` |
| `<file>: email in path` (or another kind) | a detail in a file name | rename the file |
| `private-term (entry N)` | a term from line N of your private list (comments and blank lines not counted) | remove or reword it; the term is never printed |
| `<path hidden by entry N>: private-term in path` | a file name holds a private term | rename the file |
| `<ref hidden>: ref name: private-term` | a branch or tag name holds a private term | rename the branch (`git branch -m`) or tag |
| `commit <sha> ...` from pre-push | a commit made without hooks, or before they were installed, holds a detail | rewrite that commit (`git rebase -i`, amend), then push again |
| `commit message:<line>: ...` | the message holds a detail (comment lines count only when `commit.cleanup` keeps them) | reword the message |
| `commit <sha> author name` / `committer email` / `<ref>: tagger ...: private-term` | your git identity holds a private term | set a no-reply address and a handle (`git config user.email`, `user.name`), then amend (`git commit --amend --reset-author`) or recreate the tag |
| `<ref>: tagged blob:<line>: ...` / `tagged tree <path>...` | a tag points straight at a file or folder that holds a detail | delete the tag (`git tag -d`) and tag a clean object |
| `error: no private term list found, or it is empty (ccst.piiRequireTerms is true ...)` | the list was installed as mandatory and is now missing or empty | restore the list, or `git config --local --unset ccst.piiRequireTerms` if this clone should run without it |
| `error: CCST_PII_TERMS_FILE is set but ... is not a file` | the variable names a missing file | fix or unset the variable |
| `error: ...: entry N is not a valid regular expression` | a malformed list entry | fix line N of the list |
| `ccst-hooks <hook>: .../check_pii.py is missing; rerun python3 scripts/pii_hooks.py install` | the checkout has no `scripts/check_pii.py` and the installed copy was deleted | `python3 scripts/pii_hooks.py install` from a checkout that has the script |
| `install`: `error: git config ... failed: could not lock config file` | another git process holds the repository config, or a stale `config.lock` remains | wait and rerun; remove `.git/config.lock` only if no git process is running |
| `status`: `not pointing at an existing ~/.config/ccst/git-hooks` | not installed, or the shared folder was deleted (no hook runs at all) | `python3 scripts/pii_hooks.py install` |
| `status`: `warning: not chained: push-to-checkout` | your hooks folder holds a hook the installer cannot chain | it does not run while installed; uninstall if you need it |
| `error: this repository already sets core.hooksPath to ...` (install) | another hook manager owns the setting | unset it, or merge its hooks by hand |
| `status`: `stale` or `missing` hooks, or `installed check_pii.py: stale` | the hooks were edited, or a newer or older installer wrote them | `python3 scripts/pii_hooks.py install` |
| a pre-push finding in old history on a first push to a new remote | commits from before the scrub are being published | rewrite history first (`git filter-repo --replace-text`), or push only branches based on rewritten history |
