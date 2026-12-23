## Context

`tests/test_ci_workflow.py` already requires the pull-request `exclude` list to name every macOS
version but the newest, so adding a version forces the exclude list to move with it.

## Decisions

- **Keep 3.11.** Dropping it would be a breaking change (major release) with no present benefit.
- **Matrix equals classifiers.** The classifiers are what the package tells installers it is
  tested on. A test compares the two lists.

## Risks / Trade-offs

- A dependency without a 3.14 wheel would fail the new jobs. The local 3.14 run and the manual CI
  run on the branch check this before merge.
- A push to `main` uses 5 macOS jobs (4 test, 1 install check), which is the account's macOS
  concurrency limit on the free plan, so two simultaneous runs queue.
