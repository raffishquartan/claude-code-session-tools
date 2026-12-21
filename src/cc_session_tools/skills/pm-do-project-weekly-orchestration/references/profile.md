# Per-project profile

The profile holds everything that differs between projects. The skill reads it at startup.

## Where it lives

A file in the project that the project CLAUDE.md names (a line such as "orchestration profile:
<path>"). Without that line, look for `orchestration-profile.md` in the project root. Not found:
ask once as below.

## Fields

| Field | Meaning | Default when unanswered |
|---|---|---|
| Reading list | files and records read before every orchestration (status files, decision log, thread or workstream register) | project CLAUDE.md only |
| Sources | each channel to sweep and the mirror skill that sweeps it | none; channels reported as unswept |
| Tag pattern | how orchestration session tags are named, if not the word `orchestrat` | the word `orchestrat` |
| Standing rules | rules every session and spin-off prompt repeats (disclosure limits, what may never be sent, tagging) | none |
| Time budget | the user's time per period for actions | ask each session |
| Money budget | spend allowed per period | zero |
| Concurrency cap | most high-load threads at once | 3 agents |
| Look-ahead window | days ahead to list deadlines and events | 30 |
| Handover location | where the next orchestration finds the note | `cc-sessions/<tag>/out/handover.md` |

## Asking for a missing profile

1. Ask once, in one message, for the fields with no default and any the user wants to change.
2. Proceed with the answers and the stated defaults.
3. Offer to save the answers as the profile file and, on approval, write it and add the naming line to the project CLAUDE.md.
4. Do not ask again in the same session. Project-specific rules belong in the profile, never in this skill.
