## 1. ccs

- [x] 1.1 Red: add tests that `--order-by updated` equals `update`, that list-mode `--limit` works with `start`, `update` and no order, and that a search with `--limit` and `start` exits 2 with the "search" wording; verify they fail
- [x] 1.2 Green: add the alias normaliser, slice after sorting in list mode, scope the guard to search mode, update the `--limit`/`--order-by` help and epilog; verify the tests pass

## 2. ccl

- [x] 2.1 Red: add tests running the fragment under zsh/bash with a stub `ccs` for bare, `--order-by`, `--order-by=`, `-n`, `-n3`, `--limit`, `--limit=` and `--global` invocations asserting the arguments passed and stderr notices; verify they fail
- [x] 2.2 Green: implement the defaults and notices in the fragment and update `ccl --help`; verify the tests pass

## 3. Docs and release

- [x] 3.1 Update the README `ccs`/`ccl` section; bump `pyproject.toml` to 4.13.0, run `uv lock`, add a CHANGELOG entry; verify `uv run pytest -q` and `openspec validate ccl-defaults-and-limit` pass
