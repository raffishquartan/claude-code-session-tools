## Decisions

- **A separate local file, not the private term list.** The term list is checked against the whole
  tree, and older documents already mention these names.
- **Rejected: derive the names from the skills installed on the machine.** The result would depend
  on unrelated installs.
- **A file named by the environment variable must exist**; only the default file is optional.

## Risks / Trade-offs

- CI and other contributors do not check bare private names. The maintainer's machine does.
- Names already in history, the changelog and archived changes stay: they are not sensitive enough
  to rewrite history for.
