## 1. Parallel tests, cancellation and time limits

- [x] 1.1 Failing tests for `-n auto`, the `dev` extra, the concurrency block and job timeouts
- [x] 1.2 Change `ci.yml` and `pyproject.toml`, run `uv lock`
- [x] 1.3 CHANGELOG `Unreleased` entry
- [x] 1.4 Full suite in parallel several times locally; manual CI run on the branch
- [x] 1.5 With the pull request pointed at `main`: a title edit cancels nothing, a new run cancels the old one
