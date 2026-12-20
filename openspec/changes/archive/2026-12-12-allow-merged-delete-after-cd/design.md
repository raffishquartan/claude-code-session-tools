## Decisions

The prefix is accepted only where the hook can know, from the text alone, which directory the
push will run in:

- **`&&` only.** After `;` or a newline the push runs even when `cd` fails, in another directory.
- **Absolute paths only.** A relative `cd` can be redirected by `CDPATH`.
- **No `..` component.** The shell resolves it against the path as written, the operating system
  against the symlink target.
- **Literal text only.** Unquoted letters, digits and `_./+@,-`; or a single-quoted string; or a
  double-quoted string with no `"`, `$`, backquote, backslash or `!`. No variables, globs, `~`,
  substitutions or escapes.
- **One `cd`, once.** No other command, pipe or redirection is added to the shape.

The check's `git` and `gh` calls use that directory; a directory that does not exist makes them
fail, which blocks. With a `cd` prefix the hook does not need the session's directory.

## Risks

A shell that redefines `cd` could land elsewhere, as a redefined `git` could do anything; the
hook trusts both names, as it did `git`.

A `chpwd` hook in zsh (a `direnv` hook, say) runs on the `cd` and could export `GIT_DIR` or
`GIT_CONFIG_*`, which the check would not see; a shell that already exports them has the same
effect on the push without a `cd`.

## Non-goals

`git -C <path>`, `pushd`, subshells, and any command after the push.
