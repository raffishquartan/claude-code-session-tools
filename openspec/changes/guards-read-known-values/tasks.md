## 1. Known values

- [x] 1.1 `hooks/known_values.py`; tests for values set once, chained, looped, set twice, read, evaluated and sourced
- [x] 1.2 The gate uses them for written paths; tests for both sides, including the gap with the folder in a variable
- [x] 1.3 `bash-hard-deny` uses them for `./$h` over script names

## 2. What is not a mention of a delete

- [x] 2.1 File names, `-delete` inside a name, `xargs` with a program that prints; a test that stays refused for each
- [x] 2.2 Documents written from a heredoc; tests that run the document in every way known

## 3. An unavailable review

- [x] 3.1 `ReviewUnavailable` and `CCST_REVIEW_UNAVAILABLE`; tests for ask, allow, block and an unknown value
- [x] 3.2 Bounded records and a deadline for the model call; tests with a locked store and a short deadline
- [x] 3.3 Doctor line; `onFailure: block` when unavailable reviews block

## 4. Documentation and release

- [x] 4.1 README: review text, settings and symptom table
- [x] 4.2 CHANGELOG, version 6.20.0, `uv lock`
