## Why

`ccs` can search names, files or transcripts for one text at a time. It cannot answer "sessions named api or web that mention a roll back
and have more than ten messages", and it has no way to say what sessions cost in tokens. Its `--json` output carries a name and a project
folder only.

Measured on one machine: a reply is written to the transcript as one line per content block, and each line repeats the reply's id and token
usage. In 15 transcripts, 2964 lines carried usage for 1228 replies, so a sum over lines would be more than twice too high.

## What Changes

- `ccs --where EXPR`: text terms `name:`, `path:`, `machine:`, `model:`, `uuid:` and `content:`; number terms such as `msgs:>10`, `kb:<=100`,
  `tools:!=0`, `tokens:>=100000`; `AND`, `OR`, `NOT`, parentheses and quoted text.
- `ccs --records json|csv`: one record per session, with exact message, tool and token counts and the models used, read from the transcript.
- `--group-by FIELD` sums the counts per value of a field.
- The scope, date, hook-session, emptiness, order and limit flags apply as elsewhere. The other modes and `--json` are unchanged.

## Capabilities

### New Capabilities
- `cli/ccs-query`: searching sessions with an expression, and printing them as records

### Modified Capabilities

None.

## Impact

`lib/session_query.py` and `lib/session_records.py` (new), `cli/ccs.py`, `lib/sessions.py` (the rule for "a message the user typed" becomes a
shared function), README, CHANGELOG 6.12.0.
