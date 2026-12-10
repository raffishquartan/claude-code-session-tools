## Why

Claude Code names a project's transcript directory by replacing every character that is not an ASCII letter or digit with `-`. `encode_cwd` and the delete-sessions encoder replaced only `/` and `.`, so for any project path containing `_`, a space or other punctuation the tools computed a different `~/.claude/projects/<key>` directory from the real one and missed the project's transcripts, task lists and move targets. `src/hooks/session_tag.py` already documents and implements the correct rule.

## What Changes

- `lib/rules.encode_cwd` uses `re.sub(r"[^a-zA-Z0-9]", "-", path)`; delete-sessions' `_encode_path` calls it instead of carrying its own copy.
- Patch bump 4.17.0 to 4.17.1. Paths of only letters, digits, `/`, `.` and `-` encode exactly as before. Nothing on disk moves: Claude Code already wrote under the correct key, so this corrects lookups rather than relocating data (no migration, no doctor check).

## Capabilities

### New Capabilities
- `lib/project-key-encoding`: how a project path becomes its `~/.claude/projects` key.

### Modified Capabilities

## Impact

- `src/cc_session_tools/lib/rules.py`, `src/cc_session_tools/skills/delete-sessions/scripts/delete_sessions.py`, tests, CHANGELOG, `pyproject.toml`, `uv.lock`.
- Callers of `encode_cwd`: transcript lookup (`sessions.transcript_dir_for_project`), the transcript hook, move-session (project and task keys), `ccst sessions backfill`.
