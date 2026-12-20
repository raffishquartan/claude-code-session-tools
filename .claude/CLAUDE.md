# claude-code-session-tools — Claude Code instructions

## Personal information: rules for this public repository

**This repository is public on GitHub and published to PyPI as `cc-session-tools`. Anything
committed, pushed or written into a pull request is published, and removing it later needs a history
rewrite and a force-push that breaks every clone. Never put a real personal detail into it.** Any
real personal detail needs the user's explicit confirmation, given in the user's own message for
that specific detail, before it is written anywhere listed below. A placeholder or an invented
example never needs approval.

### What counts as a personal detail

- Names of real people: the user, family members, friends, contacts, colleagues.
- Email addresses, phone numbers, postal addresses, dates of birth, payment card digits.
- The user's employer, clients, private project names and private repository names.
- Legal, medical, financial or family matters, even described without names.
- The user's own setup: which personal skills, tools, services, accounts or integrations they use,
  device and machine names, usernames.
- Home-directory paths (`/home/<name>`, `/Users/<name>`, `C:\Users\<name>`, `/mnt/c/Users/<name>`)
  and encoded forms such as `-Users-<name>-repos`, and any path that reveals a machine's layout.
- Real identifiers: account, session, message, calendar or order ids, tokens, API keys.

### What to use instead

- Prose: "the user" or "you", never a name. Write for any installer of this package, not for one
  machine.
- People in examples: `Alex`, or the placeholder users `alice`, `bob`, `carol`.
- Home paths: `/home/alice`, `/Users/bob`, `/home/<name>`, `~/...`; derive the real home at run
  time (`Path.home()`).
- Emails: `someone@example.com` (also `example.org`, `example.net`, `*.example`, `*.invalid`,
  `*.test`, forge no-reply addresses).
- Phone numbers: `07700 900000` to `07700 900999`, the range reserved for fiction.
- Projects and repositories: `project-alpha`, `project-bravo`, `project-charlie`.
- Tools and services in tests: invented names, not the user's real integrations.
- A value that is genuinely personal configuration: an environment variable or config file the
  installer supplies, never a hardcoded value (pattern: `CCST_CONFIRM_8DIGIT_GATED_TOOLS` in
  `src/hooks/confirm_8digit.py`).

`scripts/check_pii.py` accepts exactly these placeholders (its `PLACEHOLDER_USERS`,
`EMAIL_DOMAINS` and mobile range); a new dummy user outside that set fails the check.

### Where the rules apply

Everything that can be published: source, comments and docstrings, tests and fixtures, `SKILL.md`
files, README and `docs/`, every openspec artifact (`proposal.md`, `design.md`, `spec.md`,
`tasks.md`, archives included), CHANGELOG, this file, commit messages, branch and tag names, tag
messages, pull request titles, bodies and comments, and release notes.

### The guard: hooks and the private term list

- Install once per clone: `python3 scripts/pii_hooks.py install`. It writes pre-commit,
  commit-msg and pre-push hooks into the clone's git folder and points this repository's
  `core.hooksPath` at them. Each hook first runs the machine's own hook of the same name (for
  example a global secret scanner), then `scripts/check_pii.py --hook`. Check with
  `python3 scripts/pii_hooks.py status`.
- pre-commit checks staged added lines and file names; commit-msg checks the message; pre-push
  checks every new commit, its message, branch and tag names and tag messages, so a commit made
  with hooks skipped is still caught before it is published.
- Names cannot be recognised by pattern. They are caught only by the private term list, one
  regular expression per line, at `~/.config/ccst/pii-terms` (or the file named by
  `CCST_PII_TERMS_FILE`). It lives outside the repository and its terms are never printed. When a
  new personal term appears in the work (a name, project, employer, place), add it to that list,
  never to a file in this repository.
- When a list exists, install sets `ccst.piiRequireTerms=true`, so the hooks fail if the list goes
  missing. A contributor without a list can still commit; the hooks then check the general
  patterns only, as CI does.
- Before every commit and push also run `python3 scripts/check_pii.py --require-terms` over the
  whole tree. CI and the release workflow have no private list and never catch a real name.
- Never bypass a hook: no `--no-verify`, no `-c core.hooksPath=...`, no editing the generated
  hooks. A finding is fixed by changing the content. If a finding is a false positive, use a
  placeholder that passes, or change the check in its own reviewed commit.

Setup, a check for each step and an error-to-fix table: `docs/personal-details-guard.md`.

### If something leaks

1. Stop. Do not push, and do not open or update a pull request.
2. Not yet pushed: fix the content and amend or rebase the commits that carry it.
3. Already pushed or published: tell the user at once, naming the commits, refs, pull requests or
   releases involved. Do not force-push, rewrite history, delete releases or yank packages without
   the user's explicit approval. The fix is a history rewrite (`git filter-repo --replace-text`)
   and a force-push; a published package version can only be yanked; a leaked secret must be
   rotated.
4. Add the leaked term to the private term list so it is caught next time.

## Development workflow

This repo uses git worktrees for feature development. The `.worktrees/` directory
is gitignored.

### Starting a feature

```sh
git worktree add .worktrees/<branch-name> -b f/<date>-<label>
cd .worktrees/<branch-name>
uv sync --extra dev
```

### Testing in a worktree

Use `uv run` — never `uv tool install`:

```sh
uv run pytest -q                                     # all tests, including the CI mypy check (tests/test_typecheck.py)
uv run python -m cc_session_tools.cli.ccd --help     # test ccd manually
```

`uv run` keeps everything inside the worktree venv. Running `uv tool install`
from a worktree overwrites the global install's source pointer and will break
the CLIs when the worktree is deleted.

### `uv run ccst` and the auto-sync side effect

This applies to **any local checkout** — the base repo at `~/repos/claude-code-session-tools`
just as much as a `.worktrees/` feature branch — whenever its `pyproject.toml`
version differs from the globally `uv tool install`-installed version.

**`uv run ccst` still writes to the real `~/.claude`, and can fight the globally
installed `ccst`.** `ensure_synced()` (`src/cc_session_tools/lib/install_sync.py`)
runs before almost every `ccst` subcommand and compares the *invoking process's*
package version against a single shared, machine-wide "last synced version"
stamp in `~/.local/share/claude/sessions.db`. If the checkout you're running
`uv run` from has a different `pyproject.toml` version than the currently
installed tool (e.g. mid-release-bump on `main`, or any feature branch), that
version won't match the stamp, so an un-exempt command triggers a real
`install-everything --apply` — sourced from *that checkout's* bundled
skills/hooks/CLAUDE.md, applied to the live `~/.claude` directory, not
sandboxed to the checkout in any way. The next ordinary invocation of the
globally installed `ccst` then sees its own version mismatch against that
stamp and re-syncs back the other way, ping-ponging `~/.claude` between the
two versions. Exempt commands (`install-everything`, `doctor`, `repair`,
`migrate`, any `install`/`uninstall` verb, `hooks run`) are unaffected; any
other ad hoc `uv run` command during dev/testing — in the base repo or a
worktree — should be prefixed with `CCST_NO_AUTO_SYNC=1`:

```sh
CCST_NO_AUTO_SYNC=1 uv run python -m cc_session_tools.cli.ccst pdata schema list --project demo
```

### After merging a PR

Reinstall the global tool from the canonical source:

```sh
uv tool install --reinstall ~/repos/claude-code-session-tools
```

`--reinstall` is required: without it, uv detects the version number is unchanged
and silently skips the build, leaving the old binary in place.

This rebuilds the wheel from the current `main` and updates all four shims
(ccd, ccr, ccs, claude-code-usage).

No follow-up `ccst install-everything --apply` is needed: the reinstall changes the installed
version, and the next `ccst` command notices the mismatch and syncs skills, hooks, shell
functions, `CLAUDE.md` and scheduled jobs itself. Run it by hand only to see the full five-step
output, or when `ccst doctor` FAILs `install:synced` (which means an automatic sync already tried
and failed).

## Data store conventions

Any new data store added to this repo (or moved here from elsewhere) must:

- Use SQLite (WAL mode) under `~/.local/share/claude/<subsystem>.db`, one file per subsystem —
  not flat files, not hand-rolled locks. Open every connection through the shared
  connection-setup helper (WAL pragma + busy-timeout) rather than repeating the pragma setup ad
  hoc per module.
- Ship a corresponding `ccmsg`/`ccsched`/`ccst` query subcommand for its common read
  operations before being considered done — mirrors the existing per-concern-subcommand pattern
  (`hooks`, `skills`, `doctor`, `telemetry`, `gc`, `tags`). A store nobody can query except by
  opening it with a raw `sqlite3` shell isn't finished.

Rationale and full design: `data-stores-design-spec.md` and
`ccst-migration-and-cli-update-spec.md`, written in an earlier design session outside this
repository; the local plan is `docs/superpowers/plans/2026-07-13-data-store-uplift-00-overview.md`.

## Version policy

Standard SemVer as of 1.0.0 (see CHANGELOG.md's 1.0.0 entry for why the 0.x scheme was retired
early — 0.19.0 shipped a breaking on-disk change as a minor bump with no migration guard, was
yanked from PyPI, and 1.0.0 replaced it):

- **Major bump** (x.0.0): breaking changes — including any change that relocates, reformats, or
  otherwise makes existing on-disk data unreadable by old code paths until a migration step runs,
  even if no CLI flag or config contract changed. If a change like this ships, it must also ship
  a `ccst doctor` check that FAILs (not WARNs) when the migration hasn't run yet — an empty/silent
  new store is not distinguishable from a fresh install without one.
- **Minor bump** (0.x.0): backwards-compatible changes — new features, new CLI flags/subcommands,
  additive configuration.
- **Patch bump** (0.0.x): bug fixes with no interface change.

## Commit style

Imperative mood, explain WHY not WHAT. One logical change per commit. Use
conventional commit prefixes: `feat:`, `fix:`, `ci:`, `docs:`, `build:`,
`refactor:`.

## Releasing

When bumping `pyproject.toml`'s `version`, run `uv lock` and commit the regenerated
`uv.lock` in the same commit — its own `cc-session-tools` self-entry mirrors that version
and is otherwise left stale until the next unrelated `uv run` silently regenerates it.

See `.github/workflows/release.yml`. Before the first release, configure a PyPI
Trusted Publisher at pypi.org → Account Settings → Publishing:

- Project name: `cc-session-tools`
- Owner: `raffishquartan`
- Repository: `claude-code-session-tools`
- Workflow filename: `release.yml`
- Environment: (leave blank)

Then tag and push:

```sh
git tag v0.6.0
git push --tags
```

Create a GitHub Release from the tag — the workflow fires automatically, builds
the wheel and sdist, attaches them to the release, and publishes to PyPI.
