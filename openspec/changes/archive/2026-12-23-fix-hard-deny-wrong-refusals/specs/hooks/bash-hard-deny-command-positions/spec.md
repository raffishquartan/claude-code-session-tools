## MODIFIED Requirements

### Requirement: Opaque commands block on any delete mention
When a command runs code the hook cannot read - a command word that is dynamic, a glob (the command `[` is `test`, not a glob, when it holds one word, a string or file test of one word, a string comparison, or an arithmetic test of integers, `$?` and `$#`, where every word but `$?` and `$#` has no unquoted expansion, glob or brace, no quoted `$` or backtick, and no expansion other than a command substitution or one variable, not `$@`, with at most a literal default) or a brace expansion; a dynamic `-c`, `eval` or inline-script argument; a shell reading its commands from a redirect or with no input source; `source`/`.`, `trap`, `ssh`, `su`, `watch`, `script`, `flock`, `parallel`, `awk`, `perl`, `make`, `let`, `[[`; arithmetic; a function definition; a heredoc written as data in the same command as something that runs code; any construct listed under "Further constructs are opaque" in `hooks/bash-hard-deny-unreadable-code`; or text the parser cannot read - the hook SHALL NOT apply the scratchpad allowance and SHALL block the command whenever its text, raw or quote-decoded, mentions a delete verb, a `find` delete action, `xargs` or an inline-script delete call. The exact shapes in `hooks/bash-hard-deny-readable-shapes` are the only exceptions: a fixed command variable, which is checked as if written out; a read-only `awk`, which is not opaque; and an out-of-process runner in a read-only line, whose delete-mention search covers only its own words. Refusals for code the line builds or feeds, and for a decoder in an opaque line, are made first, by rule `unreadable-code`.

The refusal SHALL use rule `delete-opaque` and SHALL name, as trigger identifiers, each kind of construct that made the command opaque, in the order found: `dynamic-command-word`, `dynamic-shell-string`, `dynamic-here-string`, `shell-reads-stdin`, `interpreter-reads-stdin`, `dynamic-eval`, `dynamic-inline-script`, `dynamic-python-code`, `script-written-in-line`, `script-changed-in-line`, `xargs-supplies-code`, `git-config-include`, `opaque-runner:<runner>` (the runner's name as the hook lists it), `arithmetic`, `function-definition`, `data-heredoc-next-to-code`, `nesting-too-deep` or `unparseable`. It SHALL then name the matched delete word as `mention:<word>`, using one fixed identifier per kind of match. When `data-heredoc-next-to-code` is among the triggers, the message SHALL say that the heredoc text may be the cause and that the file can be created with the Write tool or the code run in a separate command.

#### Scenario: Heredoc fed to a shell through a substitution
- **WHEN** the command is `bash -c "$(cat <<'EOF'` followed by a line `rm -rf /home/alice/project`, `EOF` and `)"`
- **THEN** the command is blocked

#### Scenario: Script written by a heredoc and then run
- **WHEN** the command writes `rm -rf /home/alice/project` into `s.sh` with `cat <<'EOF' > s.sh` and then runs `bash s.sh`
- **THEN** the command is blocked

#### Scenario: Strings run later or elsewhere
- **WHEN** the command is `trap 'rm -rf /home/alice/project' EXIT`, `ssh host 'rm -rf x'` or `X='rm x'; eval "$X"`
- **THEN** the command is blocked

#### Scenario: Opaque command without a delete
- **WHEN** the command is `echo $((1<<2))`
- **THEN** the command is allowed

#### Scenario: Trigger names the construct
- **WHEN** the command `awk -f prog.awk notes.txt | grep -c unlink` is blocked
- **THEN** the rule is `delete-opaque` and the triggers are `opaque-runner:awk` and `mention:unlink`

#### Scenario: Single and double brackets
- **WHEN** the command is `[ -f x ] && grep -c rm x`
- **THEN** the command is allowed
- **WHEN** the command is `[[ -f x ]] && grep -c rm x`, `[ -v 'a[$(rm x)]' ]` or `set -- 'a[$(rm x)]'; [ -v "$1" ]`
- **THEN** the command is blocked

#### Scenario: Heredoc text that names a delete next to code
- **WHEN** the command writes text naming a delete into `t.py` with `cat > t.py <<'EOF'` and then runs `python3 other.py`
- **THEN** the command is blocked, and the message names the Write tool and a separate command as the ways to do it

### Requirement: Programs and options that delete are deletes
The hook SHALL treat `srm`, `rimraf`, `trash`, `trash-put`, `wipe`, and `gio trash` or `gio remove`,
as delete commands whose operands are the targets, with the scratchpad rules; `srm` and `wipe`
overwrite like `shred`. It SHALL treat as a delete whose targets cannot be known, refused with rule
`delete-outside-allowed` and trigger `delete-option:tar`, `delete-option:rsync` or
`delete-option:git-clean`: `tar` with `--remove-files` or `--recursive-unlink` (or an unambiguous
abbreviation), `rsync` with any option starting `--del`, and `git clean` without `-n` or
`--dry-run`; likewise `rclone delete`, `deletefile`, `purge`, `rmdir` or `rmdirs`
(`delete-option:rclone`) and `diskutil` with an `erase` verb (`delete-option:diskutil`).
`rsync --remove-source-files` and `--remove-sent-files` SHALL be checked as a move of
the sources to the destination by the delete-by-move rule. These names do not join the delete
words searched in opaque lines. `rm`, `trash` and `git clean` with `--help` as the only argument
SHALL NOT count as a delete.

#### Scenario: Delete programs
- **WHEN** the command is `srm -rf dir`, `npx rimraf dir`, `trash file.txt` or `gio trash file.txt`
- **THEN** the command is blocked with rule `delete-outside-allowed`

#### Scenario: Delete options
- **WHEN** the command is `tar --remove-files -cf a.tar dir`, `tar -cf a.tar --rem dir`, `rsync -a --delete src/ dst/`, `rsync -a --del src/ dst/` or `git clean -fdx`
- **THEN** the command is blocked with a `delete-option:` trigger

#### Scenario: Ordinary archive, sync and clean preview
- **WHEN** the command is `tar -czf a.tar.gz dir`, `rsync -a src/ dst/` or `git clean -n`
- **THEN** the command is allowed

#### Scenario: Delete program inside the scratchpad
- **WHEN** the command is `rimraf <scratchpad>/build`
- **THEN** the command is allowed

#### Scenario: Asking for help
- **WHEN** the command is `rm --help`, `trash --help` or `git clean --help`
- **THEN** the command is allowed
- **WHEN** the command is `rm --help x`, `rm -- --help` or `ls | xargs rm --help`
- **THEN** the command is blocked
