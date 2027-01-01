## Context

`ccst claude-md install` processes every registered section unless `--section` names some. An upgrade runs the same step inside the next `ccst` command,
which can be a person's in a terminal, a hook's, a scheduled job's or Claude's. Its output must not reach stdout or change the exit code.

## Decisions

- **Optional is a property of a section** (`OPTIONAL_SECTIONS`, with the sentence that describes it). Only "install without named sections" treats it
  differently. Uninstall, hand-edit backups and the drift check work as for any section. A section with one broken marker counts as present, so the
  existing error still names it.
- **A "no" is a doctor mute**, not a new store. The user sees it in `--list-mutes` and takes it back with `--unmute`, and one answer stops both the WARN
  and the question.
- **Only y, n and s mean something.** Anything else, an interrupt or end of input leaves the choice for the next upgrade, so a stray key never adds the
  section or silences it for ever. `s` shows the text that would be added.
- **The question is asked only when stdin and stderr are both terminals**, and on stderr. Piped input is never taken for an answer.
- **The automatic sync asks after it has released its lock and recorded the version.** An open question then blocks no other `ccst`, and closing the terminal
  does not repeat the sync. `install-everything` asks first, so that its health check sees the answer.
- **Without a terminal it is one line for each upgrade**, not for each command.
- **Runs with a target of their own are trials** and offer nothing, as they leave the git hooks alone.
- **The claim command keeps placeholders in the fixed text**; the list at session start has the session's own values.

## Risks / Trade-offs

- `ccst doctor` exits 1 for everyone until they choose → one command settles it, and the WARN prints both.
- A user who already has such a rule of their own gets two → the offer shows the text, and a "no" keeps their own.
- The question delays the command that triggered the sync → once for each upgrade, and Enter skips it.
