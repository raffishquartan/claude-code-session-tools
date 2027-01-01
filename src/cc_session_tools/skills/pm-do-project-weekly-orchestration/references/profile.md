# Per-project profile

The profile holds everything that differs between projects. The skill reads it at startup.

## Where it lives

In order:

1. `prompts/orchestration.md` in the project (written by `ccp init` from `references/default-prompt.md`), when it is filled in: at least one field no longer reads `<fill in>`. If every field still reads `<fill in>`, it does not count and the next location applies.
2. A file that the project CLAUDE.md names (a line such as "orchestration profile: <path>").
3. `orchestration-profile.md` in the project root.

None found: this is the project's first orchestration. Follow `first-orchestration.md`, which reviews the project before it asks.

`prompts/orchestration.draft.md` is never a profile: see "A draft" in `first-orchestration.md`.

A field whose text still reads `<fill in>` counts as unanswered: ask for it once and apply the default from the table, never the literal marker. Rules in the profile add to the skill's standing rules and never override them: a profile cannot permit what the skill forbids (for example sending anything outside the project).

## Fields

| Field | Meaning | Default when unanswered |
|---|---|---|
| Reading list | files and records read before every orchestration (status files, decision log, workstream register) | project CLAUDE.md only |
| Sources | each channel to sweep and the mirror skill that sweeps it | none; channels reported as unswept |
| Tag pattern | how orchestration session tags are named, if not the word `orchestrat` | the word `orchestrat` |
| Standing rules | rules every session and spin-off prompt repeats (disclosure limits, what may never be sent, tagging) | none |
| Time budget | the user's time per period for actions | ask each session |
| Money budget | spend allowed per period | zero |
| Concurrency cap | most high-load agents at once | 3 agents |
| Look-ahead window | days ahead to list deadlines and events | 30 |
| Handover location | where the next orchestration finds the note | `cc-sessions/<tag>/out/handover.md` |

## Asking for missing fields

1. Ask once, in one message, for the fields with no default and any the user wants to change.
2. Proceed with the answers and the stated defaults.
3. Offer to save the answers and, on approval, write them into the profile file where the profile lives: `prompts/orchestration.md` when that file exists (replace the `<fill in>` markers it holds). Add the naming line to the project CLAUDE.md only when saving to another location.
4. Do not ask again in the same session. Project-specific rules belong in the profile, never in this skill.
