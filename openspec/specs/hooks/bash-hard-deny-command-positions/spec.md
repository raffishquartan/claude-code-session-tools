# hooks/bash-hard-deny-command-positions Specification

## Purpose
Defines where the `bash-hard-deny` hook looks for delete commands: only in positions the shell would execute as a command, so text that merely mentions a delete verb is not blocked while nested and wrapped commands are still caught.

## Requirements

### Requirement: Delete verbs are matched only in command positions
The hook SHALL treat `rm`, `rmdir`, `unlink`, `shred` (and their `g`-prefixed names) as delete commands only when they are the command word of a simple command, after skipping leading variable assignments and shell keywords. A delete verb inside a quoted argument, an `echo`/`printf` body, a commit message, a comment or a heredoc body that is not fed to an interpreter SHALL NOT cause a block.

#### Scenario: grep pattern
- **WHEN** the command is `grep -rn "; rm -rf" src/`
- **THEN** the command is allowed

#### Scenario: echo and printf bodies
- **WHEN** the command is `echo "then rm the file"` or `printf 'x | rm y\n'`
- **THEN** the command is allowed

#### Scenario: Commit message
- **WHEN** the command is `git commit -m "stop blocking rm -rf in echo"`
- **THEN** the command is allowed

#### Scenario: Heredoc used as data
- **WHEN** the command writes a heredoc whose body contains `rm -rf /x` to a file with `cat > notes.md <<'EOF'`
- **THEN** the command is allowed

### Requirement: Nested and wrapped command positions are recognised
The hook SHALL recognise a delete command at every position the shell executes: after `;`, `&&`, `||`, `|`, `&` and newlines; inside `( ... )` subshells, `$( ... )` and backtick substitutions and process substitutions; inside the string passed to `bash -c`, `sh -c`, `zsh -c` and similar shells (also after zsh `--emulate <mode>`, in fish `-C`/`--init-command`/`--command`, and in a `-c` that follows a long option the hook does not know), and to `eval`; after `env`, `command`, `builtin`, `exec`, `nohup`, `time`, `nice`, `timeout`, `stdbuf`, `setsid` and `busybox`; after `uv run`, `uvx`, `uv tool run`, `poetry run`, `pipenv run`, `pdm run`, `hatch run`, `rye run`, `pipx run`, `conda run`, `mamba run`, `pixi run`, `mise exec`, `asdf exec`, `pyenv exec`, `rbenv exec`, `devbox run`, `launchctl asuser <uid>`, `launchctl bsexec <pid>`, zsh's `-` precommand modifier and `repeat <count>`, `bundle exec`, `direnv exec <dir>`, `arch`, `strace`, `ltrace`, `npx`, `bunx`, `pnpm exec`, `pnpm dlx`, `yarn exec`, `yarn dlx`, `nix develop -c`, `xvfb-run`, `valgrind`, `fakeroot`, `faketime <time>`, `torsocks`, `proxychains`, `proxychains4`, `dumb-init`, `tini`, `unshare`, `chroot <dir>`, `taskset <mask>`, `numactl`, `firejail`, `sandbox-exec`, `xcrun`, `op run`, `aws-vault exec <profile>`, `doppler run`, `dotenv`, `watchexec` and `entr`, where an option the hook does not know is read both as a flag and as taking the next word; after the `}` that ends a zsh `{ ... }` group without a separator, and after its `always` keyword; in the command string of `npx -c`, `nix-shell --run` and `hyperfine`; as the command run by `xargs` or by `find -exec`; in a `<<<` here-string or a heredoc fed to a shell, which is read as a command line; in a `<<<` here-string fed to `python`/`node`; and when written as `\rm`, a quoted `"rm"`, an ANSI-C quoted `$'rm'`, an absolute path such as `/bin/rm`, in any letter case (`RM`), or glued to an expansion (`rm${IFS}x`). A shell that reads its commands from a pipe (`... | bash`, `sh -s`) SHALL be refused as `hooks/bash-hard-deny-unreadable-code` describes. When the command cannot be parsed (for example an unterminated quote, an unterminated heredoc, or nesting too deep to analyse), it SHALL be treated as opaque (see below). `<<` inside arithmetic SHALL NOT start a heredoc, and a heredoc delimiter SHALL be matched literally, without expansion, after line continuations are removed.

#### Scenario: Shell -c string
- **WHEN** the command is `bash -c "rm -rf /home/alice/project"`
- **THEN** the command is blocked

#### Scenario: Shell options before the code string
- **WHEN** the command is `zsh --emulate sh -c 'rm -rf /home/alice/x'`, `fish -C 'sudo ls'` or `bash --frobnicate x -c 'rm -rf /home/alice/x'`
- **THEN** the command is blocked

#### Scenario: Substitution and subshell
- **WHEN** the command is `echo $(rm x)`, ``echo `rm x` `` or `( rm x )`
- **THEN** the command is blocked

#### Scenario: Wrappers and escapes
- **WHEN** the command is `env FOO=1 rm x`, `command rm x`, `nohup rm x`, `timeout 5 rm x`, `\rm x` or `/bin/rm x`
- **THEN** the command is blocked

#### Scenario: Here-strings, pipes into a shell, case and expansion tricks
- **WHEN** the command is `bash <<< 'rm x'`, `echo 'rm x' | bash`, `RM x` or `rm${IFS}x`
- **THEN** the command is blocked

#### Scenario: find and xargs
- **WHEN** the command is `find . -name '*.pyc' -delete`, `find . -exec rm {} \;` or `ls | xargs rm`
- **THEN** the command is blocked

#### Scenario: Unparseable command falls back
- **WHEN** the command is `rm x "unterminated`
- **THEN** the command is blocked

#### Scenario: Package-runner and tracing wrappers
- **WHEN** the command is `uv run rm -rf /home/alice/x`, `uv run --with requests rm -rf /home/alice/x`, `uv run --unknown-flag rm -rf /home/alice/x`, `uvx rm x`, `bundle exec rm x`, `poetry run rm x`, `direnv exec . rm x`, `arch -arm64 rm x` or `strace -f rm x`
- **THEN** the command is blocked

#### Scenario: Wrappers that run ordinary programs
- **WHEN** the command is `uv run pytest -q`, `uv run --frozen --no-sync pytest -q`, `uv run python -m foo`, `uv run pytest -k test_unlink > log.txt` or `npx prettier --check .`
- **THEN** the command is allowed

#### Scenario: zsh grammar
- **WHEN** the command is `repeat 1 rm -rf /home/alice/x`, `- rm -rf /home/alice/x`, `{ true } always { rm -rf /home/alice/x }` or `mise exec -- rm -rf /home/alice/x`
- **THEN** the command is blocked

### Requirement: Delete-by-move into the scratchpad stays blocked
The hook SHALL treat `/private/tmp` and `/private/var/tmp` as tmp-like destinations for the delete-by-move check and SHALL apply that check to `mv` commands in every recognised command position, so a file outside a tmp-like location cannot be moved into the scratchpad. Moving a file within the scratchpad or out of it SHALL be allowed.

#### Scenario: Move into the scratchpad
- **WHEN** the command is `mv /home/alice/notes.txt <scratchpad>/notes.txt`
- **THEN** the command is blocked

#### Scenario: Move nested in a shell string
- **WHEN** the command is `bash -c "mv notes.txt /tmp/"`
- **THEN** the command is blocked

#### Scenario: Move within the scratchpad
- **WHEN** the command is `mv <scratchpad>/a.txt <scratchpad>/b.txt`
- **THEN** the command is allowed

### Requirement: Opaque commands block on any delete mention
When a command runs code the hook cannot read - a command word that is dynamic, a glob (the command `[` is `test`, not a glob, when it holds one word, a string or file test of one word, a string comparison, or an arithmetic test of integers, `$?` and `$#`, where every word but `$?` and `$#` has no unquoted expansion, glob or brace, no quoted `$` or backtick, and no expansion other than a command substitution or one variable, not `$@`, with at most a literal default) or a brace expansion; a dynamic `-c`, `eval` or inline-script argument; a shell reading its commands from a redirect or with no input source; `source`/`.`, `trap`, `ssh`, `su`, `watch`, `script`, `flock`, `parallel`, `awk`, `perl`, `make`, `let`, `[[`; arithmetic; a function definition; a heredoc written as data in the same command as something that runs code; any construct listed under "Further constructs are opaque" in `hooks/bash-hard-deny-unreadable-code`; or text the parser cannot read - the hook SHALL NOT apply the scratchpad allowance and SHALL block the command whenever its text, raw or quote-decoded, mentions a delete verb, a `find` delete action, `xargs` or an inline-script delete call. The exact shapes in `hooks/bash-hard-deny-readable-shapes` are the only exceptions: a fixed command variable, which is checked as if written out; a read-only `awk`, which is not opaque; and an out-of-process runner in a read-only line, whose delete-mention search covers only its own words; a Markdown document written from a heredoc that nothing else in the line can reach, which does not make the line opaque; file names beside a heredoc of text, which are no mentions; and a loop that runs the scripts of the current folder, each of which is read. Refusals for code the line builds or feeds, and for a decoder in an opaque line, are made first, by rule `unreadable-code`.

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

### Requirement: Analysis errors block
Any error while the hook analyses a command SHALL block the command with a message saying it could not be analysed, because a hook that crashes is treated as non-blocking and the command would run unchecked. The analysis SHALL grow linearly with the length of the line, and SHALL stop with rule `analysis-error` when it passes a fixed work budget or about 2 seconds, well inside the hook's 5-second timeout, because a hook that times out is also treated as non-blocking.

#### Scenario: Unrepresentable escape
- **WHEN** the command is `rm -rf /home/alice/project $'\UFFFFFFFF'`
- **THEN** the command is blocked

#### Scenario: Long line
- **WHEN** the command is 2000 segments such as `bash g1.sh; bash g2.sh; ...` followed by a delete
- **THEN** the analysis finishes in under a second and the command is blocked

#### Scenario: Analysis past its budget
- **WHEN** the analysis of a command passes its work budget
- **THEN** the command is blocked with rule `analysis-error`

### Requirement: Case patterns are not command positions
The hook SHALL treat the patterns of a `case` statement as data, and the commands in its lists,
and substitutions in its word or patterns, as command positions.

#### Scenario: Catch-all pattern
- **WHEN** a command contains `case "$s" in completed*) true;; *) false;; esac`
- **THEN** it is not blocked as a delete

#### Scenario: Delete inside a case list
- **WHEN** the command is `case x in *) rm file;; esac`
- **THEN** it is blocked

#### Scenario: Not a case statement
- **WHEN** `case` is quoted, or follows a redirection or an assignment
- **THEN** the following lines are checked as commands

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

### Requirement: Code held in options and environment values is read as a command line
The hook SHALL check as a command line, with every rule: the value of each `git -c key=value`
(without a leading `!`); the value of `git --config-env=key=VAR` when the line assigns `VAR`
literally; each value set with `git config`; each git option value that git runs as a command
(`grep -O` and `--open-files-in-pager`, `--upload-pack`, `--receive-pack`, `--exec`, `--to-cmd`,
`--cc-cmd`, `clone -u`, `ls-remote -u`, `rebase -x`/`--exec`, `bisect run`, `submodule foreach`,
`difftool -x`/`--extcmd`, `filter-branch` filters); the command of an `ext::` remote URL, in any git argument or setting (`%%` read as `%`, `% ` as a space, `%s`/`%S`/`%G` as placeholders); and the value of an assignment (prefix, `env`
or `export`) to `GIT_PAGER`, `PAGER`, `MANPAGER`, `GIT_EDITOR`, `EDITOR`, `VISUAL`,
`GIT_SEQUENCE_EDITOR`, `GIT_SSH_COMMAND`, `GIT_SSH`, `GIT_EXTERNAL_DIFF`, `GIT_ASKPASS`,
`SSH_ASKPASS`, `SUDO_ASKPASS`, `GIT_PROXY_COMMAND`, `LESSOPEN`, `LESSCLOSE`, `BROWSER`, `FCEDIT`,
`RSYNC_RSH`, `PROMPT_COMMAND`, `PS0`, `PS1`, `PS2`, `PS4`, `PROMPT`, `RPROMPT` and
`GIT_CONFIG_VALUE_<n>`, and each value inside `GIT_CONFIG_PARAMETERS`. The literal value of any
assignment that contains `$(`, a backtick or `<(` SHALL also be checked as a command line. The
literal text of `watch`, the `ssh` remote command, `trap`, `su -c`, `script -c`, `flock -c` and
`emulate -c` SHALL be checked as a command line, and these runners stay opaque.

#### Scenario: Pager and alias values
- **WHEN** the command is `git -c core.pager='rm -rf ~' log`, `git -c alias.st='!rm -rf ~' st` or `GIT_PAGER='rm -rf ~' git log`
- **THEN** the command is blocked

#### Scenario: Command-valued git options
- **WHEN** the command is `git grep -O'rm -rf ~' x` or `git grep --open-files-in-pager='rm -rf ~' x`
- **THEN** the command is blocked

#### Scenario: Environment-carried configuration
- **WHEN** the command is `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.x GIT_CONFIG_VALUE_0='!rm -rf ~' git x`
- **THEN** the command is blocked

#### Scenario: Values evaluated by the shell, and runner text
- **WHEN** the command is `PS4='$(cat f | sh)' bash -xc :`, `X='a[$(cat f|sh)]'; echo $((X))`, `watch 'r\m -rf /home/alice/x'` or `emulate sh -c 'rm -rf /home/alice/x'`
- **THEN** the command is blocked

#### Scenario: git ext:: transport
- **WHEN** the command is `git -c protocol.ext.allow=always fetch 'ext::rm -rf /home/alice/x'` or `git clone 'ext::rm% -rf% /home/alice/x' y`
- **THEN** the command is blocked

#### Scenario: Ordinary settings
- **WHEN** the command is `git -c color.ui=always log` or `git -c user.name=Alex commit -m x`
- **THEN** the command is allowed

### Requirement: A computed command word is matched against what it can become
A brace command word SHALL be treated as able to name any program. For a command word with an
unquoted expansion, the hook SHALL also consider the value written out when the variable is
assigned literally exactly once in the line, both whole and up to its first blank; and any program
when the variable is line-built (`hooks/bash-hard-deny-unreadable-code`), assigned more than once
or non-literally, or when `IFS` is assigned anywhere in the line. These candidates SHALL only add
to the name pattern used before this change, never replace it.

#### Scenario: Value split after glued text
- **WHEN** the command is `CMD=$(cat payload.txt); $CMD<CR>` (a carriage return glued after the expansion, no delete word in the line)
- **THEN** the command is blocked

#### Scenario: Brace command word
- **WHEN** the command is `{r,}m -rf /home/alice/x`
- **THEN** the command is blocked

#### Scenario: Helper held in a variable
- **WHEN** the command is `S=/opt/tools; $S/report.sh --today`
- **THEN** the command is allowed

### Requirement: The parser reads continuations and glued parentheses as the shell does
The parser SHALL skip a backslash-newline wherever bash removes it before reading the line: after
`$` (so `$\<newline>X` is an expansion and `$\<newline>'...'` ANSI-C text), inside a parameter
name, inside an operator (`<\<newline><<` is `<<<`, `&\<newline>&` is `&&`), before the `(` of a
process substitution, and in a heredoc delimiter. It SHALL keep a backslash-newline inside single
quotes, `$'...'` and comments. A `(` that directly follows word text SHALL be read with its
balanced contents as part of that word, except in an array assignment (`name=(...)`) and a
function definition (`name ()`). zsh's unbraced flag forms `$~NAME`, `$=NAME`, `$^NAME` and `$+NAME`
SHALL be read as expansions of `NAME`, and `=(...)` at the start of a word as a process
substitution.

#### Scenario: Continuation after a dollar sign
- **WHEN** the command is `X=rm; $\<newline>X -rf /home/alice/x` or `$\<newline>'\x72m' -rf /home/alice/x`
- **THEN** the command is blocked

#### Scenario: Continuation inside a redirection operator
- **WHEN** the command is `cat <\<newline><< EOF`, then a line `rm -rf /home/alice/x`, then `EOF`
- **THEN** the command is blocked

#### Scenario: zsh unbraced flags
- **WHEN** the command is `X=rm; $~X -rf /home/alice/x` or `X='rm -rf /home/alice/x'; $=X`
- **THEN** the command is blocked

#### Scenario: Glued group is part of the word
- **WHEN** the command is `ls *(.)`
- **THEN** the parse has one command, `ls`, and the command is allowed

### Requirement: Inline interpreter code that shells out to a delete is a delete
Inline `python -c` code SHALL be checked by the same call check as Python script files and
heredocs, so a call to a delete function or a shell-out whose literal command starts with a delete
verb is refused with rule `inline-delete`. Inline `node -e` or `-p` code that calls a
`child_process` function (`exec`, `execSync`, `execFile`, `execFileSync`, `spawn`, `spawnSync`)
with a literal command starting with a delete verb SHALL be refused with rule `inline-delete`.

#### Scenario: Python shell-outs
- **WHEN** the command is `python3 -c "import os; os.system('rm -rf /home/alice/x')"` or `python3 -c "import subprocess; subprocess.run(['rm','-rf','/home/alice/x'])"`
- **THEN** the command is blocked with rule `inline-delete`

#### Scenario: Node shell-out
- **WHEN** the command is `node -e "require('child_process').execSync('rm -rf /home/alice/x')"`
- **THEN** the command is blocked with rule `inline-delete`

#### Scenario: Shell-out to a harmless program
- **WHEN** the command is `python3 -c "import subprocess; subprocess.run(['git','status'])"`
- **THEN** the command is allowed
