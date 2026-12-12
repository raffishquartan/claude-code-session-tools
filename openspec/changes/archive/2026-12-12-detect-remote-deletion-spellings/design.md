## Decisions

- **The parsed detector replaces the text detector.** Keeping both would leave commit messages and
  quoted text that mention a deletion blocked. What the old one caught through `git submodule
  foreach` and similar is handled by following those subcommands' command arguments.
- **Parsed detection**: skip git's global options (those taking a value: `-C`, `-c`, `--git-dir`,
  `--work-tree`, `--namespace`, `--config-env`, `--super-prefix`, `--attr-source`) to the
  subcommand; `push` or a computed subcommand. Long options match by prefix of `--delete`,
  `--mirror`, `--prune`; a short cluster counts when `d` appears before `o` (whose value may be
  attached); a refspec counts when it starts `:` or `+:` and names something; a `-c` setting that
  sets a deleting push refspec, mirror or prune counts.
- **A command the hook cannot read** is a deletion when its text has `git ... push` followed, with
  no separator between, by a delete, mirror or prune option or an empty-source refspec. A push
  that reads arguments from `xargs` is one when the command shows such an argument anywhere.
- **A computed argument** counts only if its literal start already does (`:$BRANCH`). `git push
  origin "$BRANCH"` is ordinary and stays allowed.
- **The merged-branch exception is unchanged**: only the exact command shape is ever checked.

## Non-goals

Aliases (configured or `-c alias.*`) and `help.autocorrect`, mirror, prune or push settings in git
config files, a wholly computed refspec or flag (including `$EMPTY:main`), `xargs` input read from
a file, scripts and inline interpreter code that run git, `git send-pack`, and deletion through
`gh` or an API.
