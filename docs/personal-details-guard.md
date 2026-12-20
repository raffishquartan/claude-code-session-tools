# Personal-details guard

This repository is public. `scripts/check_pii.py` rejects personal details (home-directory paths,
email addresses, UK mobile numbers, and any term from a private list kept outside the repository),
and `scripts/pii_hooks.py` installs git hooks that run it on every commit and push. The rules on
what counts as a personal detail and which placeholders to use are in `.claude/CLAUDE.md`.

Both scripts use only the Python standard library and need `python3` on `PATH`.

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

This writes `pre-commit`, `commit-msg` and `pre-push` into `<git-common-dir>/ccst-hooks` (inside the
clone's git folder, shared by every worktree) and sets this repository's `core.hooksPath` to that
folder. When a private list loaded, it also sets `ccst.piiRequireTerms=true`, so the hooks fail if
the list later goes missing.

Check: `python3 scripts/pii_hooks.py status` ends with `installed` and exits 0.

### 3. Confirm your own hooks still run

A repository `core.hooksPath` replaces any global one, so each installed hook first runs the hook
of the same name that git would otherwise have run: from the global `core.hooksPath`, else the
system one, else `.git/hooks`. It passes the same arguments and input and stops if that hook fails.

Check: the `chained hooks folder` line of `status` names your global hooks folder (or `.git/hooks`)
and lists the hooks found there.

### 4. Confirm the hooks block

```sh
printf 'mail someone@%s\n' mailprovider.com > guard-test.md
git add guard-test.md
git commit -m "guard test"        # must fail, reporting guard-test.md:1: email
git rm -q --cached guard-test.md
```

Check: the commit fails and nothing was committed. Then delete `guard-test.md`.

## What each hook checks

| Hook | Checks | Does not check |
|---|---|---|
| pre-commit | added lines of the staged diff, names of staged added or changed files | the working tree, removed lines, deleted files |
| commit-msg | every line of the message file, comment lines included | |
| pre-push | for each pushed ref: every commit not yet on that remote (added lines against the first parent, added file names, message), local and remote ref names, annotated tag messages | ref deletions, removed lines, the remote URL |

No hook scans the clone's own location, the hook files or git's temporary files, so a private
term in a folder name never causes a finding. A first push to a remote with no remote-tracking
branches scans every commit being published.

None of them checks commit author or committer names and emails, binary files, or anything done
with the hooks bypassed (`--no-verify`, `-c core.hooksPath=`); the rules forbid bypassing. CI and
the release workflow run the general patterns over the whole tree but have no private list.

## Uninstalling

```sh
python3 scripts/pii_hooks.py uninstall
```

Removes the hooks folder, the repository `core.hooksPath` and `ccst.piiRequireTerms`. Your own
global hooks apply again.

## Errors and fixes

| Message | Cause | Fix |
|---|---|---|
| `<file>:<line>: email` / `home-path` / `mobile` | a real-looking detail in content | replace it with a placeholder from `.claude/CLAUDE.md` |
| `<file>: email in path` (or another kind) | a detail in a file name | rename the file |
| `private-term (entry N)` | a term from line N of your private list (comments and blank lines not counted) | remove or reword it; the term is never printed |
| `<path hidden by entry N>: private-term in path` | a file name holds a private term | rename the file |
| `<ref hidden>: ref name: private-term` | a branch or tag name holds a private term | rename the branch (`git branch -m`) or tag |
| `commit <sha> ...` from pre-push | a commit made without hooks, or before they were installed, holds a detail | rewrite that commit (`git rebase -i`, amend), then push again |
| `commit message:<line>: ...` | the message holds a detail; with `git commit -v` the diff below the scissors line counts too | reword the message, or commit without `-v` |
| `error: no private term list found, or it is empty (ccst.piiRequireTerms is true ...)` | the list was installed as mandatory and is now missing or empty | restore the list, or `git config --local --unset ccst.piiRequireTerms` if this clone should run without it |
| `error: CCST_PII_TERMS_FILE is set but ... is not a file` | the variable names a missing file | fix or unset the variable |
| `error: ...: entry N is not a valid regular expression` | a malformed list entry | fix line N of the list |
| `ccst-hooks <hook>: scripts/check_pii.py is not in this checkout; personal-detail check skipped` | the checked-out branch predates the guard | nothing to do; your own hooks still ran. Rebase onto `main` to get the check |
| `error: this repository already sets core.hooksPath to ...` (install) | another hook manager owns the setting | unset it, or merge its hooks by hand |
| `status`: a hook is `stale` or `missing` | the hooks were edited or an older installer wrote them | `python3 scripts/pii_hooks.py install` |
| a pre-push finding in old history on a first push to a new remote | commits from before the scrub are being published | rewrite history first (`git filter-repo --replace-text`), or push only branches based on rewritten history |
