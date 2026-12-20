## Why

The hook's shell parser does not know `case` syntax. A pattern such as `*)` is read as a command
named `*`, which could be any delete verb, so a harmless polling loop is blocked as a delete.

## What Changes

- The parser reads `case WORD in [(]pattern[|pattern]...) list ;; ... esac`: patterns are data,
  the lists are commands, and substitutions in the word or a pattern are still commands.
- Anything in pattern position that is not that shape is a parse error, which the hook already
  treats as unreadable (blocked when it mentions a delete).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/bash-hard-deny-command-positions`: `case` patterns are not command positions.

## Impact

`src/hooks/shell_parse.py` only. Patch release 4.18.1.
