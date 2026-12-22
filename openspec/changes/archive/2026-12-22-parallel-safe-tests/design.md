## Decisions

- `tempfile.mkstemp(prefix=..., suffix=".sh", dir="/tmp")`: exclusive creation, no retry loop. The
  existing `chmod 0o755` keeps the mode as before.
- The test fixture, not the hook, changes: loosening a security check to suit a test runner is the
  wrong trade, and narrowing the `popen` match needs its own review.
- The timeout tests keep a bound so that a child that is never killed still fails.
