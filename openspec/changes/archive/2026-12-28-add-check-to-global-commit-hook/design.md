## Context

`lib/git_hooks.py` surveys the shared folder (the global `core.hooksPath`) and each repository's own `.git/hooks`. It writes files that are
missing and leaves the rest alone.

## Goals / Non-Goals

**Goals:** a session's commit is checked on any computer with a global hooks folder, without a manual step.

**Non-Goals:** editing hooks in repositories, where a tool often generates them; editing push hooks, whose input has to be passed on;
finding or changing the source a dotfile manager deploys from.

## Decisions

- **Edit the deployed file only.** If a deployment tool overwrites it, the next install or upgrade puts the check back, and `ccst doctor`
  WARNs meanwhile. Supporting each tool's source layout would cost more than that gap.
- **Where the line goes:** before the first line that is not blank or a comment. Nothing can end the hook earlier, no here-document can be
  open there, and the line works with and without `set -eu`.
- **A marker comment above the line** identifies what `ccst` wrote, so removing it restores the exact bytes. A line pasted by hand has no
  marker and is left alone, and so is one whose marker was edited. A file of comments without a last newline gets none.
- **What is edited:** a regular, executable, UTF-8 file with LF line ends whose first line names `sh`, `bash`, `dash`, `ksh` or `zsh`, and
  whose first command does not start with a quote or `//` and has no comment ending in a backslash above it (scripts in two languages do). Anything
  else is reported.
- **Replace, do not write in place.** A shell reads a script while it runs, so a new file with the same mode is renamed over the old one.
- **The copy** goes to `git-hook-backups/` in the data folder, named after the hook and a hash of its content. Repeated edits of the same
  text keep one copy, and git never sees it as a hook.
- **A missing global folder is created.** This was avoided so far because it hides that the user's own hooks are gone. The upgrade line
  now says that the folder was created and that hooks of the user's own that were there must be restored.
- **`core.hooksPath` not set:** unchanged. The hook files are created in each repository under the repository root. Setting it would make
  git ignore every repository's own hooks.
- **On by default,** as the missing hooks already are, with the same switch, `CCST_GIT_HOOKS=0`.

## Risks / Trade-offs

- An upgrade edits a file the user wrote → a copy is kept, one line on stderr says so and how to undo it.
- A dotfile manager sees the deployed file as changed, and may ask or stop instead of overwriting → the README says to put the line in its
  source too, which stops that.
- A `ccst` that is installed but broken refuses a session's commits. This holds for every hook `ccst` writes; the README's error table covers it.
- A hook file that other events link to runs the check for those events too. Rare, and it affects sessions on a protected branch only.
- Without a global `core.hooksPath`, repositories outside the repository root are not checked.
