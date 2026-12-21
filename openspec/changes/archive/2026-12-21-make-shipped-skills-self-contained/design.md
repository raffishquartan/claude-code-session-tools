## Context

A sweep of `src/`, `README.md`, `docs/`, `tests/` and `openspec/specs/` for the names of the 71
skills installed on the maintainer's machine that this package does not ship found the references
listed in the proposal. The sweep cannot find a reference to a skill the sweeper does not know
about, which is why the new test works from the text rather than from a list of outside names.

## Decisions

- **Detect by form, with a denylist behind it.** The review showed that a "word skill on the same line"
  rule misses wrapped lines and names with no nearby "skill", and flags about 20 ordinary backticked
  words. The test therefore counts a name only when it is a slash name, or sits next to the word "skill"
  (before it, or in a list after it; wrapped lines joined, backticks optional), and additionally fails on
  any name in `OUTSIDE_SKILLS`, the skills this package once named, wherever the name appears. Ordinary
  kebab-case words that the form rule still catches are listed in `NOT_SKILLS`, each with a reason.
  Known limit: an outside skill named with no "skill" word next to it and not in `OUTSIDE_SKILLS` is not
  caught; the list is extended when one is found.
- **Built-in commands need no entry.** Single-word slash commands (`/compact`, `/loop`) never match the hyphenated-name pattern, so no list of built-ins is kept. (Hyphenated built-ins would need a `NOT_SKILLS` entry.)
- **Placeholders pass.** `mirror-project-<source>-records` contains `<`, so it does not match the kebab
  pattern; the naming convention for generated skills stays in `pm-create-project-mirror-skill`.
- **Phase 1 of the audit skill keeps its content.** The OneDrive cleanup guidance is rewritten in the
  skill's own words (look for device-suffixed copies, treat ambiguous hyphen suffixes as low
  confidence, hand deletions over as a reviewable script) so the skill works with any scanner or a plain `find`.
- **Not fixed on purpose:** the bootstrap prompt (installer-facing, optional companion) and the historical
  plans under `docs/superpowers/`.

## Risks

- A false positive on an ordinary backticked word: the pattern requires the word "skill" within the
  same sentence or a leading slash, and the test prints the file and token so a reviewer can tell.
