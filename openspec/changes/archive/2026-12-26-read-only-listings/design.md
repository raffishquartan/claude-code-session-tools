## Decisions

- **Whitelist the program `xargs` runs, not its options.** The added file names are unknown and one can look like an option, so the
  program must be harmless with any argument. That leaves out `sort` (`-o`), `uniq` (output operand), `tee`, `awk`, `git`, `find`,
  `env`, `make` and `xargs` itself.
- **`-I` takes only `{}`.** GNU `xargs` replaces the marker in the program name too, so a marker such as `stat` would let the input name
  the program.
- **An unquoted `-I{}` is one literal word.** Empty braces never expand in bash or zsh; the parser already accepted a bare `{}`.
- **`find` options are a whitelist**, so `-exec`, `-ok`, `-delete`, `-fprint` and options of later releases stay out.
- **Nothing changes about where output can go.** The whole line must still be read-only: no pipe into code, no file redirect, no
  non-literal word.

- **Stock tools are assumed.** A `grep` replaced by a program with a filter option is as trusted here as in a line without `awk`, which
  was already allowed.

## Not changed

- **A heredoc that names a delete, written in the same command as code that runs, is still refused.** The hook cannot tell whether that
  code runs the text. The refusal already says what to do: use the Write tool, or a separate command.
- A command held in a variable, or a function, in a line that names a delete.
- An `awk` program that compares with `>`, which could also write a file.
