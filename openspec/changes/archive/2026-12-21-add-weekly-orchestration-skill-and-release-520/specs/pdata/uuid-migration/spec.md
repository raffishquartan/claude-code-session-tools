## ADDED Requirements

### Requirement: The way back to 3.x installs from the release tag
Every place that tells a user to return a machine to the last format 3 release (the runbook, the
migration preconditions, the format 3 only explanation and the runbook test) SHALL give the single
command `uv tool install "git+https://github.com/raffishquartan/claude-code-session-tools@v3.16.2"`,
built from one constant in `lib/pdata/formats.py`, and SHALL NOT tell the user to install
`cc-session-tools==3.16.2` from PyPI. The two existing requirements on the runbook and on rollback are unchanged; this one adds the install source. Because the tag installs a distribution named
`cc-session-tools` whose commands clash with `claude-code-session-tools`, the guidance SHALL say to run
`uv tool uninstall claude-code-session-tools` before that install and
`uv tool uninstall cc-session-tools` before installing `claude-code-session-tools` again.

#### Scenario: Runbook recipe
- **WHEN** a user follows the rollback or the unpublished-changes recipe in the runbook
- **THEN** the recipe uninstalls the 4.x tool, installs from the tag, and later uninstalls the tag-installed tool before `uv tool install claude-code-session-tools --upgrade`

#### Scenario: Precondition message
- **WHEN** `ccst pdata migrate-uuid` refuses because the database has unpublished format 3 changes
- **THEN** its message names the tag install command and both uninstall steps, not a PyPI pin

#### Scenario: The old release's auto-sync is switched off
- **WHEN** a recipe installs the release from its tag
- **THEN** the same code block exports `CCST_NO_AUTO_SYNC=1` after the install, because that release runs an install sync before most commands and would rewrite the real `~/.claude` from its older bundle, and the swap back unsets it and runs `ccst doctor`

#### Scenario: One swap sequence
- **WHEN** the unpublished-changes recipe and the rollback recipe need the 3.x tool
- **THEN** both refer to one subsection that closes sessions, disables the pdata jobs, checks the tag's commit id, uninstalls the current tool, installs from the tag and exports the opt-out, and that states never to install `cc-session-tools` from PyPI (an unpinned install gets a stub) and how to restore the current tool if the tag install fails
