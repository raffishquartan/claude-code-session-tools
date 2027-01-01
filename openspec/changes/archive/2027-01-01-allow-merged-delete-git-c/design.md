## Decisions

- **Same conditions as `cd`.** Both forms name a directory that the text alone determines: absolute, literal, no `..`. The
  check asks git for the remote in that directory, so it looks at the repository that the push goes to.
- **No other option.** `-c`, `--git-dir` and a second `-C` can send the push somewhere else than the check looked, so they
  stay refused.

## Risks

- None added: the command that is allowed does the same as the `cd` form.
