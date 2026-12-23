## Context

The `test` job is a static `os` x `python-version` matrix.

## Decisions

- A `matrix.exclude` list chosen by expression: the macOS 3.11 and 3.12 entries when
  `github.event_name == 'pull_request'`, otherwise empty. One job definition stays.
  A separate macOS job was rejected: it would duplicate the steps.
- A test reads `ci.yml` and pins the whole expression: the event condition, the `[]` fallback, the
  operating system of each excluded entry, and that the excluded versions are every matrix version
  except the newest (compared as numbers).

## Risks

- macOS-only faults on 3.11 or 3.12 surface on `main` after merge. Accepted by the maintainer.
