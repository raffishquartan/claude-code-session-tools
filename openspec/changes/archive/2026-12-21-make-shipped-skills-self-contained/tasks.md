## 1. Test first (red)

- [x] 1.1 Add `tests/test_shipped_skill_references.py`: collect skill-use tokens from every shipped skill's text files (not `tests/` folders), fail on names that are not shipped skills or `NOT_SKILLS`; unit-test the collector on sample strings (slash form, name next to "skill", wrapped lines, placeholder, single-word built-in, path-like tokens).
- [x] 1.2 Run it against the current tree and confirm it fails on exactly the known outside references (denylist layer included).

## 2. Skill text (green)

- [x] 2.1 `pm-project-mirror-reference/SKILL.md`: generic description and wording; point to `/pm-create-project-mirror-skill`.
- [x] 2.2 `pm-create-project-mirror-skill/SKILL.md`: replace the known-mirror-skills sentence with kinds of source it can mirror; check `references/` for the same.
- [x] 2.3 `pm-update-central-files/SKILL.md`: three mentions become "the project's correspondence mirror skill, if it has one".
- [x] 2.4 `pm-pdata-do-audit-and-prepare-to-migrate/SKILL.md`: rewrite the `resolve-onedrive-conflicts` mentions.
- [x] 2.5 `analyse-cc-usage/SKILL.md` and `do-executor-critic-assessor-loop/SKILL.md`: drop outside names.
- [x] 2.6 Reword the code comments in `lib/scheduler/notify.py`, `lib/pdata/sync_notify.py`, `lib/pdata/reorganize.py`.
- [x] 2.7 Update `tests/test_mirror_reference_skill.py` marker phrases (names out, pointer to the creating skill in), add marker assertions for the audit skill's phase 1 to `tests/test_pdata_audit_skill.py`, and fix the `resolve-onedrive-conflicts` mention in `openspec/specs/pdata/migration-guidance/spec.md`.

## 3. Verify and release prep

- [x] 3.1 `python3 scripts/check_pii.py --require-terms`, `uv run mypy src`, full `uv run pytest -q`.
- [x] 3.2 CHANGELOG `[5.1.1]` Changed entry, bump `pyproject.toml` to 5.1.1, `uv lock`.
- [x] 3.3 Archive the change (`openspec archive`), sync specs.
