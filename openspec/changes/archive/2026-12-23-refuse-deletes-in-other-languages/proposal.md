## Why

`bash-hard-deny` knows four Python delete spellings and two Node ones in inline code. The everyday others
(`Path(...).unlink()`, `os.rmdir`, `from shutil import rmtree`, `fs.rmSync`) pass, and an agent can write
them by accident.

## What Changes

- Python deletes and shell-outs are found under any name an import or plain assignment gives them, in
  inline code, heredocs, piped code and script files. Inline code gains `Path.unlink`, `Path.rmdir`,
  `os.rmdir` and `os.removedirs`.
- Node deletes are found by method name in inline code, heredocs and script files, with the Bun and Deno
  forms in `bun -e` and `deno eval`.
- Ruby and Perl delete names count as delete mentions beside those programs. Deletes in `Rscript -e`,
  `R -e` and `julia -e` code are refused.
- The scratchpad and temp-file allowances for inline code cover the new Python spellings; the scratchpad
  one covers the new Node spellings.
- A timer and size limits refuse a command whose analysis would outlast the hook's timeout.
- Minor release 5.5.0.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-inline-deletes`: which deletes in other languages are refused, and where.

### Modified Capabilities

- `hooks/bash-hard-deny-unreadable-code`: the documented limits.

## Impact

`src/hooks/hard_deny_languages.py` (new), `src/hooks/bash_hard_deny.py`,
`tests/test_bash_hard_deny_inline_deletes.py` (new), README, CHANGELOG, version files. No pinned outcome
changes.
