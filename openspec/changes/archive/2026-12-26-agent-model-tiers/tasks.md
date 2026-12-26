## 1. Record and comparison

- [x] 1.1 Failing tests for `lib/model_review.py`: load the record, parse the page row, compare (newer, numeric, older, new family, missing family), fetch failures, headers
- [x] 1.2 `reviewed-models.json` and `lib/model_review.py`
- [x] 1.3 Test tying the record to `family_fallbacks`

## 2. Command and job

- [x] 2.1 Failing CLI tests: `models status`, `models check` exit codes 0, 3, 4 and the opt-out
- [x] 2.2 Wire `ccst models` in `cli/ccst.py`, including the help text
- [x] 2.3 Failing test, then `agent-model-review-weekly` in `bundled_jobs.py`

## 3. Skill

- [x] 3.1 Failing tests on the skill text: a row per recorded family, ids equal to the record, the Fable rule, `ccst models check`. The scenarios about what a session then does are checked by reading
- [x] 3.2 Rewrite `SKILL.md`, including the frontmatter description

## 4. Documentation and release

- [x] 4.1 README: command, job, opt-out (also what else it switches off), what is sent, the "no network service" statement, error-to-fix table
- [x] 4.2 CHANGELOG, version 6.6.0, `uv lock`; full suite, mypy, PII check
