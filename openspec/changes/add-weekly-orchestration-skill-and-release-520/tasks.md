## 1. Part B: runbook install from the release tag

- [ ] 1.1 Red: update `tests/test_pdata_uuid_migration_runbook.py` to require the tag install command, both uninstall commands, and no `cc-session-tools==` pin in the runbook or in the migrate-uuid and format messages
- [ ] 1.2 Green: add the constants to `lib/pdata/formats.py`; use them in `migrate_uuid.py` (`_reinstall_recipe`, fork message) and `formats.format3_only_message`
- [ ] 1.3 Green: update `docs/pdata-uuid-migration-runbook.md` (step 0.2 text, unpublished-changes recipe, rollback recipe, troubleshooting row at line 335/336) with the uninstall and tag-install steps; update `tests/test_distribution_name.py` if it pins the old allowance
- [ ] 1.4 Verify only with `git ls-remote --tags origin v3.16.2` and `git show v3.16.2:pyproject.toml`; never run the old version

## 2. Part A: the skill

- [ ] 2.1 Red: `tests/test_weekly_orchestration_skill.py` with marker phrases for each spec requirement
- [ ] 2.2 Green: write `SKILL.md`, `references/profile.md`, `references/spin-off-prompts.md`, `references/handover.md` in `src/cc_session_tools/skills/pm-do-project-weekly-orchestration/`
- [ ] 2.3 Register: README skills list, any skill-count or coverage test, `tests/test_shipped_skill_references.py` (add NOT_SKILLS entries with reasons only if needed), `tests/test_date_format_conformance.py` if it lists skills
- [ ] 2.4 Read the skill text by eye for outside skill names, people, projects, services and legal or family matters

## 3. Part C: release 5.2.0 prep

- [ ] 3.1 `pyproject.toml` version 5.2.0; run `uv lock`; commit `uv.lock` with it
- [ ] 3.2 CHANGELOG: check every chunk's entries are present and correct, add this chunk's (skill; runbook install), rename `[Unreleased]` to `## [5.2.0] - 2026-12-21`, add a fresh empty `[Unreleased]`
- [ ] 3.3 Check README and docs for stale statements (for example "mirror skills live outside this package"); no tag

## 4. Checks and archive

- [ ] 4.1 Full pytest and mypy, `openspec archive add-weekly-orchestration-skill-and-release-520`, `python3 scripts/check_pii.py --require-terms`, commit
