## 1. Scrub remaining comment-level personal mentions

- [x] 1.1 Reword `src/hooks/pdata_sync.py`'s two "the user" docstring mentions to "the user". Verify:
      a grep of `src/hooks/pdata_sync.py` for the maintainer's name returns nothing.
- [x] 1.2 Reword `src/cc_session_tools/lib/pdata/resolve.py`'s "the user" mention to "the user".
      Verify: a grep of `src/cc_session_tools/lib/pdata/resolve.py` for the maintainer's name returns nothing.
- [x] 1.3 Reword this repo's `.claude/CLAUDE.md` "user-added" mention to generic phrasing.
      Verify: a grep of `.claude/CLAUDE.md` for the maintainer's name returns nothing.
- [x] 1.4 Run `uv run pytest -q` (full suite) and confirm it is unaffected (comment-only change).
