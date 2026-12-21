## Why

Skills shipped in this package name skills that live outside it: the two mirror skills list
`mirror-project-correspondence-records`, `mirror-project-dictum-records`,
`triage-untagged-project-dictum-records` and `mirror-project-messaging-app-records`;
`pm-update-central-files` names the correspondence mirror skill; `pm-pdata-do-audit-and-prepare-to-migrate`
depends on `resolve-onedrive-conflicts` and its scanner; `analyse-cc-usage` names `open-browser-tab`;
`do-executor-critic-assessor-loop` names `openspec-apply-change`. An installer who does not have
those skills gets instructions that point at nothing. The package is public and installed by
people with other skill sets, so a shipped skill may name only skills shipped in the same package
(plus Claude Code built-ins).

## What Changes

- `pm-project-mirror-reference` describes "mirror skills" generically and points to
  `/pm-create-project-mirror-skill` for creating one; no particular mirror skill is named.
- `pm-create-project-mirror-skill` drops its list of known mirror skills and talks about the kinds
  of source it can mirror (email, case portals, messaging apps such as WhatsApp or iMessage, online
  forums, call and meeting recordings, shared drives, ticket trackers). The `mirror-project-<source>-records`
  naming pattern for a skill it creates stays.
- `pm-update-central-files` refers to "the project's correspondence mirror skill, if the project
  has one", not to a named skill.
- `pm-pdata-do-audit-and-prepare-to-migrate` phase 1 describes sync-conflict cleanup in its own
  words (what to look for, what to do with low-confidence pairs, handing deletions over as a
  reviewable script) instead of invoking an outside skill.
- `analyse-cc-usage` says "open the page in the user's authenticated browser" without naming a skill.
- `do-executor-critic-assessor-loop` drops the `openspec-apply-change` aside.
- Code comments that name the outside `notify-user` and `mirror-project-correspondence-records`
  skills are reworded.
- A new test fails when a shipped skill's text names a skill that is not shipped in the package
  and not a Claude Code built-in.
- Patch release 5.1.1.

## Capabilities

### New Capabilities
- `skills/shipped-skill-references`: shipped skills name only shipped skills.

### Modified Capabilities
- `skills/pm-project-mirror-reference`: the installed skill no longer names particular mirror skills.

## Impact

- Skill text only plus one test; no CLI, hook or data change. Version 5.1.0 to 5.1.1.
- Historical plans under `docs/superpowers/` keep their old wording (history, not shipped skills).
- `docs/global-claude-md-bootstrap-prompt.md` describes `notify-user` as an optional companion
  skill; it is a setup prompt for the installer, not a shipped skill, and is left as is.
