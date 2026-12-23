## Context

The tests that failed under `pytest -n auto` are fixed by the parallel-safe change this one is
stacked on. The workflow runs on `pull_request` `edited` so that retargeted stacked PRs get CI, and
a job-level guard skips title and body edits.

## Decisions

- **Concurrency group is the PR number only for events that run jobs**, and the unique run id for
  everything else. Workflow-level concurrency applies before job guards, so a plain per-PR group
  would let a title edit cancel a real run and then skip.
- **Unique group outside pull requests**, not `cancel-in-progress: false`: a shared group keeps
  only one pending run, which would drop runs for intermediate commits on `main`.
- **`-n auto` in the workflow, not in `addopts`**, so a local run of one test keeps plain output.

## Risks / Trade-offs

- A test that is only safe serially can fail now and then in CI. Five local parallel runs and a
  manual CI run check this before merge.
- Cancellation only happens on a pull request that targets `main`. It is checked by pointing this
  change's own pull request at `main` for the check and pointing it back afterwards.
- Re-running an older pull-request run joins that pull request's group and cancels a newer run.
  Accepted: a re-run is deliberate, and the newer run can be re-run too.
