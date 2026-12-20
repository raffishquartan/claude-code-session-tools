## Why

The package is published on PyPI as `cc-session-tools`, while the repository, the user's mental
model and the config repository's docs all say `claude-code-session-tools`. The PyPI project is being
emptied (every old release removed), and every old pin already breaks, so a rename now costs
nothing extra. Version 5.0.0 is already a breaking release.

## What Changes

- The PyPI distribution is named `claude-code-session-tools` (`pyproject.toml` `name`, lock
  file self-entry).
- Code that asks for the installed version, or for the latest version on PyPI, uses the new name:
  `cc_session_tools.__version__`, `claude_code_usage.__version__`, the `ccst doctor` PyPI check, the
  upgrade hint in the context-window hook, the installer script, README badges and install lines.
- The Python import package `cc_session_tools`, the commands (`ccd`, `ccr`, `ccs`, `ccst`,
  `ccmsg`, `ccsched`, `claude-code-usage`, `cccs-stats`) and every on-disk location (including
  `~/.cache/cc-session-tools/`) are unchanged.
- Docs, skill texts and active specs that name the distribution say the new name.
- Not changed: CHANGELOG history, archived OpenSpec changes, historical plans and design notes under
  `docs/superpowers/`, and pins of old releases in the pdata migration runbook and its messages
  (those releases exist only under the old name; see design).
- CHANGELOG 5.0.0 gets a `Changed` entry with the upgrade steps (uninstall the old tool, install
  the new one).

## Capabilities

### New Capabilities

- `install/distribution-name`: the distribution name used for install, upgrade and version lookup.

### Modified Capabilities

None (mentions of the name in existing specs are updated as text, no behaviour changes).

## Impact

Anyone with `cc-session-tools` installed must install `claude-code-session-tools`: `uv tool
upgrade cc-session-tools` finds no 5.0.0. A placeholder release under the old name tells them so.
The config repository's install line changes. The PyPI trusted publisher is registered for the new
project name.
