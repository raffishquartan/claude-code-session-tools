## MODIFIED Requirements

### Requirement: Non-OK results render as a two-line record
`ccst doctor`'s normal output (`format_results`) and its `--drift` report
(`format_drift_report`) SHALL render each WARN/FAIL result as the check's `[STATUS] name` on its
own line, followed by the check's reason as a separate, indented block on the line(s) below —
never concatenated onto the same line as `[STATUS] name`. A muted result that `--all` shows SHALL have the header line
`[MUTED] name (STATUS)` instead.

#### Scenario: A single WARN result
- **WHEN** `ccst doctor` reports one WARN result
- **THEN** the output's first line is `[WARN] <name>` and the reason text appears indented below
  it, not on the same line

#### Scenario: Multiple results stay visually separated
- **WHEN** `ccst doctor` reports two or more non-OK results
- **THEN** each result's `[STATUS] name` header line is distinguishable from the indented reason
  text of the result before it, regardless of terminal width

#### Scenario: A muted result
- **WHEN** `ccst doctor --all` reports a muted WARN result
- **THEN** its header line is `[MUTED] <name> (WARN)` with the reason indented below it
