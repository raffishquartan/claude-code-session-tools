## 1. Encoder

- [x] 1.1 Red: tests for underscore, space and punctuation paths, agreement with the hook encoder, delete-sessions key and a backfill project with an underscore; verified failing
- [x] 1.2 Green: `encode_cwd` uses the non-alphanumeric rule; delete-sessions calls it

## 2. Release

- [x] 2.1 CHANGELOG 4.17.1, `pyproject.toml` bump, `uv lock`; full suite and `openspec validate` pass
