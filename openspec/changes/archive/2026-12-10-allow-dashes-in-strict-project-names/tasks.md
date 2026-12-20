## 1. Rule

- [x] 1.1 Red: update `tests/test_rules.py` and the move-session validator and integration tests for dashed names, malformed names, dashed tag suffixes and a dashed destination with a derived tag; verify the new ones fail
- [x] 1.2 Green: change `PROJECT_NAME_STRICT_RE` and its error text; verify pass

## 2. ccd prompts

- [x] 2.1 Red: add `tests/test_prompts.py` cases for a correct, mistyped and unprefixed tag with a dashed project; verify they fail
- [x] 2.2 Green: compare as many leading terms as the project name has; verify pass

## 3. Docs and release

- [x] 3.1 Update `docs/design.md` and the move-session `SKILL.md`; bump to 4.16.0, `uv lock`, CHANGELOG; verify `uv run pytest -q` and `openspec validate` pass
