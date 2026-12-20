## 1. Rename

- [x] 1.1 Test first (red, then green): patch `importlib.metadata.version` and assert both `__version__` lookups call it with `claude-code-session-tools`; patch `httpx.get` and assert the doctor PyPI URL
- [x] 1.2 `pyproject.toml` name, `uv lock`
- [x] 1.3 `__init__` version lookups, doctor PyPI URL and text, context-window hook hint and its test
- [x] 1.4 `install-everything.sh`, README, `.claude/CLAUDE.md`, docs, skill texts, active specs
- [x] 1.4a `install-everything.sh` detects an installed `cc-session-tools` tool and prints the upgrade steps; `.claude/CLAUDE.md` gets the maintainer cleanup line
- [x] 1.5 Grep gate over src, tests, scripts, README, installer, `docs/` (not `docs/superpowers/`), `.claude/` and active specs: no `cc-session-tools` except the pinned `==<release>` pdata migration commands and the `.cache/cc-session-tools` data path (explicit allowlist)

## 2. Release notes and checks

- [x] 2.1 CHANGELOG 5.0.0 `Changed` entry with upgrade steps
- [x] 2.2 Full pytest, mypy, `uv lock --check`, `scripts/check_pii.py --require-terms`; CI install check passes with the new name
- [ ] 2.3 Before the v5.0.0 tag: the pending publisher for `claude-code-session-tools` exists (user step)
