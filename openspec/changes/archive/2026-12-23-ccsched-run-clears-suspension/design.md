## Context

Commit 5e76b67 (2026-07-10) stopped `ccsched run` from overwriting the whole job state and, with it,
made "a successful run keeps the suspension" explicit in a test. No reason is recorded.

## Decisions

- **A successful manual run resumes the job.** It is direct evidence that the job works, and the
  alternative state (failure count 0, suspended) is invisible in `ccsched list`.
- **Alternative rejected: keep the suspension and print a hint.** It keeps a second manual step that
  is easy to miss.
- **Only the manual path changes.** The scheduler never runs a suspended job.

## Risks / Trade-offs

- A manual run uses the caller's shell environment, so it can succeed where the scheduled run fails.
  The job is then suspended again, with a notification, after 10 scheduled failures.
