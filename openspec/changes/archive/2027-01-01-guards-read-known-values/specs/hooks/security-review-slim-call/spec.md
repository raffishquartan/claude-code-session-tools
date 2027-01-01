## RENAMED Requirements

- FROM: `### Requirement: Failure remains non-blocking`
- TO: `### Requirement: A review that fails is put to the user`

## MODIFIED Requirements

### Requirement: A review that fails is put to the user
An unsupported flag or child failure SHALL yield an "unavailable" review message, and the hook SHALL ask the user whether the command may run.
`CCST_REVIEW_UNAVAILABLE` SHALL change that answer to `allow` or `block`; any other value SHALL mean ask, and
`CCST_ENFORCE_8DIGIT=warn` SHALL mean allow. The hook SHALL never silently
retry with a heavier invocation.

#### Scenario: child exits non-zero
- **WHEN** the review child exits non-zero
- **THEN** stderr shows `[security review unavailable: ...]`, the hook exits 0 with the decision `ask`, and telemetry records verdict `unavailable`

#### Scenario: no verdict
- **WHEN** the review's answer holds no verdict and `CCST_REVIEW_BLOCK` is not set
- **THEN** it counts as unavailable, in the answer and in telemetry

#### Scenario: set to allow
- **WHEN** the review times out and `CCST_REVIEW_UNAVAILABLE=allow`
- **THEN** the command is allowed

#### Scenario: set to block
- **WHEN** the review times out and `CCST_REVIEW_UNAVAILABLE=block`
- **THEN** the hook exits 2 and names the setting

## ADDED Requirements

### Requirement: The review answers within the hook's time limit
The model call SHALL end at most 38 seconds after the review began, and the hook SHALL wait at most one second for the review's records to be
written once the verdict is known, whichever tier gave it. A record that cannot be written SHALL NOT change the verdict.

#### Scenario: locked database
- **WHEN** another process holds the lock of the review's database
- **THEN** the verdict is given without waiting for the lock to be released

### Requirement: Doctor shows the review settings
`ccst doctor` SHALL say what happens to a command the review calls dangerous and to one it could not check, and SHALL warn about an unknown
value of `CCST_REVIEW_UNAVAILABLE`.

#### Scenario: unknown value
- **WHEN** `CCST_REVIEW_UNAVAILABLE=never` is set
- **THEN** the check warns and lists the values it accepts
