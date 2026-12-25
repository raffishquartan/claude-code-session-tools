# gate-no-overwrite

## Why

A session replaced existing files with new content, and what was there could not be brought back.
Replacing a file needs a code that says so, but asking for every write would bury the person.

## What Changes

- A new shell action kind, `overwrite`: a code is needed when a write would destroy content git
  cannot restore (an untracked, ignored or uncommitted file). The approval line starts with
  `REPLACES=` and names the files.
- Free: a file committed and unchanged; a file this session created; content this session last
  wrote; an empty file; identical content; temporary folders; partial edits (`Edit`, `sed -i`, `>>`).
- Covers `Write`; `>` redirections, `tee`, `cp`, `mv`, `rsync`, `install`, `ln -f`, `truncate`,
  `dd`, `curl -o`, `wget -O`; and `git restore`, `checkout`, `reset --hard`, `clean -f` and
  `switch -f` when they would discard uncommitted work.

## Impact

- New `src/hooks/overwrite.py`; `shell_actions.py`, `confirm_8digit.py`, `gate_ledger.py`,
  `bash_hard_deny.py` (records truncating redirections), README, CHANGELOG, version 6.3.0.
