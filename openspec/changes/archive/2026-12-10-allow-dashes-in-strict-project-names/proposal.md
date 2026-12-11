## Why

Project directories under the strict root had to match `^[a-z0-9]+$`, so a project called `evernote-migration` had to be named `evernotemigration`. Dashes are a normal way to write project names and ccst already uses the same shape for kebab-case names elsewhere (pdata record groups, job names).

## What Changes

- `PROJECT_NAME_STRICT_RE` becomes `^[a-z0-9]+(-[a-z0-9]+)*$`: single dashes between lowercase alphanumerics. Underscores, uppercase, and leading, trailing or doubled dashes are still rejected, and the error text says so.
- Underscores stay banned: a dash and an underscore both encode to `-` in `~/.claude/projects` keys, so allowing both would let `evernote-migration` and `evernote_migration` share one key.
- Tag rules are unchanged. A tag suffix must start with `<project>-` plus a label; because validation and tag derivation always use the known project name, the project/label boundary never has to be parsed from the tag.
- `ccd`'s typo and missing-prefix prompts used only the first dash term of the tag; they now compare as many leading terms as the project name has.
- Docs: `docs/design.md`, move-session `SKILL.md` "Strict-root rules", tests. Minor bump 4.15.0 to 4.16.0.

## Capabilities

### New Capabilities
- `cli/strict-project-names`: the strict-root project-name rule and how tags relate to dashed project names.

### Modified Capabilities

## Impact

- `src/cc_session_tools/lib/rules.py`, `src/cc_session_tools/lib/prompts.py`, `tests/test_rules.py`, `tests/test_prompts.py`, move-session tests and `SKILL.md`, `docs/design.md`, `CHANGELOG.md`, `pyproject.toml`, `uv.lock`.
- Existing undashed project names are unaffected.
