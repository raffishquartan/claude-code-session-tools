# install/distribution-name Specification

## Purpose
Fixes the name under which the package is installed, upgraded and looked up, so hints, version
lookups and the PyPI check all agree.

## Requirements

### Requirement: Distribution name

The package SHALL be published and looked up under the distribution name
`claude-code-session-tools`. The import package `cc_session_tools` and the console scripts SHALL keep
their names.

#### Scenario: Installed version lookup
- **WHEN** `cc_session_tools.__version__` or `claude_code_usage.__version__` is read from an installed package
- **THEN** it is the version of the installed `claude-code-session-tools` distribution

#### Scenario: PyPI check
- **WHEN** `ccst doctor` checks for a newer release
- **THEN** it requests `https://pypi.org/pypi/claude-code-session-tools/json`

#### Scenario: Upgrade hints
- **WHEN** a hook, doctor line or installer script tells the user how to install or upgrade
- **THEN** the command names `claude-code-session-tools`, and no hint names `cc-session-tools` except the pdata migration guidance that uninstalls the tag-installed old package and installs the last format 3 release from its git tag, never from PyPI, and the `install-everything.sh` refusal that tells a user holding the old package to uninstall it
