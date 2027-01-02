## 1. Rewriting, test first

- [x] 1.1 Find names in text: shell reader, code in Markdown, reasons for what is not changed
- [x] 1.2 Property test: other text stays byte for byte the same, a second run changes nothing
- [x] 1.3 Which files: defaults, protected folders, the global `CLAUDE.md` with imports and copies
- [x] 1.4 `ccst names rewrite`, `--write`, `--undo`; one helper for replacing a file, shared with the ignore block

## 2. Checking, test first

- [x] 2.1 Open a store without making a file
- [x] 2.2 Planner: stores, folders, space, messages, mutes, jobs, texts
- [x] 2.3 `ccst names check`; doctor checks `names:stale-texts`, `names:no-folder`, `names:case`

## 3. CCST's own texts

- [x] 3.1 Test over bundled texts and printed commands, then qualify them all

## 4. Documentation and release

- [x] 4.1 README: both commands, a check for each step, error table, the rule for shared files
- [x] 4.2 CHANGELOG, version 6.26.0 and `uv.lock`
