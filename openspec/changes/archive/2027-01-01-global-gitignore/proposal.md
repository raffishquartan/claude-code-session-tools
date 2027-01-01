## Why

CCST writes files into the folders that sessions run in: session notes and screenshots (`cc-sessions/`), record dumps, migration archives and logs,
unreviewed prompt drafts. Nothing makes git ignore them. In a repository that does not, `git add -A` stages private notes, and a push publishes them.
The README only tells the user to add `cc-sessions/` by hand. Repositories will get records in a later release, so the files must be ignored before that.

## What Changes

- `ccst install-everything` and upgrades keep a block, between `# CCST START` and `# CCST END`, in the user's global git ignore file. It names every file
  and folder that CCST makes for itself, and `.worktrees/`.
- New: `ccst git-ignore install` and `ccst git-ignore uninstall`, dry run unless `--apply`.
- `CCST_GIT_IGNORE=0` turns it off.
- Install first names the folders whose git repository tracks record dumps, with the line that keeps new ones in it.
- New doctor checks `git:ignore` (FAIL: the block is missing or old) and `git:ignored-but-tracked` (WARN).
- `ccd` prints one line when git does not ignore `cc-sessions/` in the folder it starts in.

Not ignored, because the user may want them in git: `CLAUDE.md`, `prompts/orchestration.md`, `correspondence/`, `meetings-and-calls/`, `workstreams/`,
`workstreams-archived/`.

## Capabilities

### New Capabilities

- `install/global-gitignore`: the block in the user's global git ignore file, how it is written, checked and removed, and the line that `ccd` prints.

### Modified Capabilities

None.

## Impact

`lib/global_ignore.py` (new), `lib/git_hooks.py`, `lib/orch.py`, `lib/paths.py`, `lib/install_sync.py`, `lib/doctor.py`, `cli/ccst.py`, `cli/ccd.py`, tests, README,
CHANGELOG. Minor release (6.25.0). The user's file is changed without being asked, as the git hooks step does; a copy is kept and the change is announced.
