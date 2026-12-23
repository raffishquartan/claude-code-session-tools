## Why

The main hook file was 199,629 characters. The hook refuses to read a shell script over 200,000 characters that
names a delete, and a test runs it on its own source, so the next change to the file would have failed.

## What Changes

- Move the Python source analysis to `src/hooks/hard_deny_python_source.py`, and the command scan's tables and
  records to `src/hooks/hard_deny_scan_types.py`. The moved lines are unchanged; no behaviour changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None.

## Impact

`src/hooks/bash_hard_deny.py` (about 171,500 characters after the move), two new modules, CHANGELOG.
