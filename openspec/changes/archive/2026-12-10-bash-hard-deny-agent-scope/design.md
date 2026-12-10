## Context

Checks 1-3 parse the command (`shell_parse`) and are precise. Checks 5 and 6 (script files, interpreter heredocs) are regex text scans and cause the false positives.

## Decisions

- **Shared /tmp is a second allowed root next to the scratchpad**, passed through `HookContext.shared_tmp` so unit tests of the hook can omit it. All path checks go through one helper that tries each root.
- **Python is parsed with `ast`, other languages keep the text scan.** Parsing is exact for the language the false positives came from. A bash script can parse as Python (`rm -rf /x` is a valid expression), so the parse is used only when the interpreter word is `python*`.
- **Dynamic code falls back to text.** `exec`, `eval`, `compile`, `getattr`, `__import__`, `importlib.import_module` make the parse inconclusive, so text naming a delete still blocks.
- **Command-position interpreter regex** replaces "interpreter word anywhere on the line".
- Rejected: call-graph analysis of what really executes (a delete in a function the script calls still executes, so any call counts); allowing `/tmp` for script files and heredocs (the scratchpad does not allow it either).

## Adversarial review findings

- Other sessions' scratchpads are inside `/tmp`, so any session can now delete another's. Accepted: the request is "/tmp or any subdirectory"; the previous protection was incidental.
- `from os import remove; remove(p)` and `import os as o` are not seen by the parse or by the old text scan. Unchanged gap.
- The `ccmsg` false positive was reproduced with a subject containing `python`; claim and archive were already allowed and now have tests.
- A data heredoc next to a code runner (write a script with `cat`, then run it) stays blocked when its text mentions a delete: the script does not exist yet when the hook runs, so the hook cannot read it. The block message points at Write plus a second command.
