# Keeping a mirror skill up to date (phase 8)

A mirror skill depends on something the user does not control. It is correct on the day it is written and drifts afterwards. Build the checks in, so drift shows up as a clear message instead of missing or wrong records.

## What drifts

| Source kind | Typical drift | What to do in the skill |
|---|---|---|
| MCP tools | A tool is renamed, removed or changes its fields | Confirm each tool name with a tool search at the start of a run; if a named read tool is missing, stop at phase 3 and report which |
| Browser pages | Layout, labels or sign-in flow change | Use stable identifiers where the page offers them; on a failed step report the step and the page text seen, never improvise a different path |
| Local app data (chat apps, mail clients) | Database or export format changes with an app update, new message types appear | Check the app or schema version at the start; list unsupported message types in the report as `undecodable` instead of dropping them |
| Exports and APIs | Fields added, renamed or paginated differently | Validate the shape of the first unit and fail loudly on an unexpected one |

Existing mirror skills may lack items 1 and 2; add them when one of them is next changed.

Messaging apps change most often (new message kinds such as polls, edits, view-once media, reactions, status updates, and changes in how the local database or the bridge stores them). A mirror skill for one must:

- keep a list of the message kinds it handles and report each unhandled kind per run;
- record what it does with edited and deleted messages (archive the version seen, note the edit or deletion in the transcription, never rewrite an archived unit);
- state which devices and which history window the access path can see.

## Build into every mirror skill

1. A **Last verified** line in `references/sources.md`: the date, the source or app version, and the tool names or schema checked.
2. A **start-of-run check** in phase 3 that compares what is there now with that line and reports differences before any unit is opened.
3. A line after the report tables that names the units that could not be read or understood (`undecodable`, unresolved participants, missing visual records): they are listed, never silently skipped. The renderer has no such section, so this is prose after its output.
4. **Marker-phrase tests** for the stated limits and the hard stops.

## Offer a reminder

At the end of phase 8, offer the user a recurring check. Use `manage-recurring-cc-jobs-using-ccsched` to schedule a dry-run of phases 3 and 4 on the stated period (monthly is typical; weekly for a messaging app), whose output is a one-line result: "still reads" or the first difference found. Run `ccsched --help` before writing the command, and create the job only after the user agrees. Set `--timeout` well above the 120 seconds default, since opening units takes time, and keep the job to reading: it must not write files or records.

## When a drift is found

Fix `references/sources.md` in the same change that updates the **Last verified** line, add a marker-phrase test for the new behaviour, and tell the config repository's session if a provided-skills list or a pin needs to change.
