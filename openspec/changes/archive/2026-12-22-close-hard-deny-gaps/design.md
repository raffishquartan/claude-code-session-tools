# Design

## Context

See proposal.md for the gaps and the cost evidence. Current structure that matters here:

- `src/hooks/bash_hard_deny.py`: `_scan_whole` parses the line and `_scan_command` walks each
  simple command (keywords, assignments, `_WRAPPERS`, shells, `eval`, `xargs`, `find`, git, `mv`,
  delete verbs). A construct it cannot read appends an opacity identifier; `_check_parsed_deletes`
  then refuses an opaque line only when its text mentions a delete. Rule 10 (`sudo`) is the raw
  pattern `(^|[;&|]\s*)sudo\s`. `_check_script_file` tokenises the raw text with `str.split`, finds
  an interpreter word and reads the next operand from the hook process's own cwd.
- `src/hooks/shell_parse.py`: words keep the quote-removed value with each expansion replaced by
  `DYNAMIC`; the parser does not record which variable an expansion names, and drops heredoc bodies
  after scanning their substitutions. `_dollar` reads the character after `$` without skipping a
  backslash-newline, operators are matched character by character, and an unquoted `(` always opens
  a subshell. zsh's unbraced `$~X`, `$=X`, `$^X` are read as literal text.
- `src/hooks/hard_deny_shapes.py`: the three readable shapes (chunk 7). They only allow more; this
  change only refuses more, and every shape's rewrite or allowance still passes through the full
  check, so they compose.
- The pinned corpus `tests/data/bash_hard_deny_outcomes.json` (394 entries, 105 allowed).

## Threat model and the one principle

The hook guards against the agent doing harm by accident or because a prompt injection told it to.
It is not a sandbox. An agent's casual workaround after a refusal is exactly a reversed string
(`rev`), a string concatenation or an overwrite, which no delete-mention search can see. So:

- **Where the line itself builds or feeds code, the refusal is unconditional** (`unreadable-code`)
  unless the hook can read that code in full, in which case it reads it with every rule.
- Code read from disk or a remote host (`make test`, `bash existing.sh`, `ssh host cmd`) keeps the
  delete-mention check, because the line does not create it.
- Code built inside an interpreter's own program (`exec`, `os.system('r'+'m ...')`, Node
  `fs.rmSync`) is a documented known gap. Reading a Turing-complete program for every way it can
  build a string is an arms race the hook cannot win; the existing call parse keeps catching the
  literal forms.

## Goals / Non-Goals

**Goals:**
- Close every channel by which the line itself builds or feeds code the hook cannot read.
- Decide privilege commands, wrappers and option-borne code from parsed words.
- Make the parser read backslash-newlines, glued parentheses and zsh's unbraced flags as the shells
  do.
- Keep every listed common line allowed, and pin it.

**Non-Goals:**
- Code read from disk or a remote host.
- Code built inside interpreter programs beyond the existing literal call checks.
- Anything that spans two Bash calls.
- `git rm`, overwriting or truncating files, containers (`docker run -v /:/h ...`).

## Decisions

### D1. Two strengths of refusal

`unreadable-code` refuses whatever the line mentions, for code the line builds or feeds. Where a
construct reads code from disk, or the measured cost of an unconditional refusal was high (any
dynamic inline script: 3,127 allowed lines; any computed runner argument: 116; any computed redirect
target: about 150), it becomes an opacity trigger, so the delete-mention check and the decoder check
(D8) apply.

### D2. Parser (additive fields)

- `Word.expansions: tuple[Expansion, ...]`, `Expansion(kind, name, ops)`. `kind` is `param`,
  `special` (`$1`..`$9`, `$@`, `$*`, `$#`, `$_`, `$?`, `$$`, `$!`, `$-`, `$0`), `command`
  (`$(...)`, backticks, `<(...)`, `>(...)`, zsh `=(...)`), `arith`, or `unknown` (a literal NUL in
  the input). `ops` is the operator text of a braced parameter (`:-`, `/a/b`, `@P`, `!`, zsh
  `(flags)`, `~`, `=`, `^`) or of zsh's unbraced forms `$~X`, `$=X`, `$^X`, `$+X` (any run of those
  characters before the name). `Expansion.transformed` is true for any `ops` other than a plain
  default (`-`, `:-`). `Word.split_risk` marks an unquoted expansion.
- `Word.glob_groups`: the text of each `(...)` glued to word text (below).
- `SimpleCommand.heredocs: tuple[Heredoc, ...]` with `body`, `expands` and the body's expansions;
  `SimpleCommand.procsub: bool` for a command parsed inside `<(...)`, `>(...)` or `=(...)`.
- Backslash-newline: skipped wherever bash removes it before tokenising and the parser did not:
  after `$` (`$\<newline>X`, `$\<newline>'...'`, `"$\<newline>X"`), inside a `$NAME` identifier,
  in operator runs (`;&|`, `&>`), in redirection operators (`<\<newline><<` is `<<<`), before the
  `(` of a process substitution, and in a heredoc delimiter (removed before quote removal and the
  `expands` test). Single quotes, `$'...'` and comments keep it, as bash does (verified).
- A `(` that directly follows word text is read with its balanced contents as part of the word,
  except after an assignment prefix ending in `=` (array assignment, unchanged) and when only blanks
  and `)` follow (function definition, unchanged). Substitutions inside it are still parsed. bash
  treats this as a syntax error or an extglob pattern, zsh as a glob qualifier or group, so word
  text is right for both; today the parser makes it a subshell (`ls *(.)` reads as running `.`).
  A word with a glob group never counts as a literal delete target.
- `=(` at the start of a word is zsh process substitution: a `command` expansion.

Existing callers ignore the new fields. Every field gets parser tests.

### D3. Line-fed names

`fed_names(commands)` is the set of parameter names whose value the line can set to text the hook
did not read. It is computed for the whole line and extended by every nested text the scan parses
(`bash -c`, `eval`, here-strings, heredoc bodies, scanned option values), so an exported value
reaches a nested shell. A name is fed when:

- an assignment word (leading, prefix, assignment-only, or an argument of `export`, `declare`,
  `typeset`, `local`, `readonly`) gives it a value with a `command`, `special`, `unknown` or fed
  expansion, or a transformed expansion of any assigned name;
- a `for NAME in` list holds such an expansion;
- it appears as a whole token in a word of `read`, `mapfile`, `readarray`, `printf`, `getopts`,
  `vared`, `zparseopts`, `let`, `print`, `zle`, `set`, `shift`, `eval` or `source`;
- an expansion sets it with `:=`, `=` or `::=`;
- it is `PWD` or `OLDPWD` after a `cd`, `pushd` or `popd` with a computed operand.

An expansion is line-fed when its kind is `command`, `unknown` or `special` other than `$?`, `$$`,
`$!`, `$-`, `$0`; when its name is fed; when it is transformed and its name is assigned anywhere in
the line; or when its name is set implicitly: `REPLY`, `MAPFILE`, `OPTARG`, `MATCH`, `match`,
`reply`, `BASH_REMATCH`, `COPROC`, and zsh's `argv`, `ARGC`, `pipestatus`. Positional parameters
always count.

Literal assignments are not fed: their value is line text that the delete-mention and decoder checks
already read. Environment variables the line does not assign are not fed: the Bash tool keeps no
variables between calls. Rejected: every name assigned in the line counts (2,036 lines).

### D4. Code positions (`line-built-code`)

A code position is a word or text a shell or runner executes as code: the `-c` string of a shell
(and later words when the string itself is computed), every argument of `eval`, `emulate ... -c`,
the operand of `source`/`.`, a shell's script operand; a heredoc body or here-string fed to a program
reader (D5); the `awk` program, `-f` value, gawk `-e`/`--source`; the `-e`/`-E`/`-r`/`-c` code of
`perl`, `ruby`, `php`, `lua`, `osascript`, `Rscript`, `expect`; the remote command of `ssh`;
`su -c`; the arguments of `watch`, `trap`, `at`, `batch`, `parallel`, `tmux`, `screen`;
`script -c`, `flock -c`; `make --eval`/`-f`; `npx -c`; `nix-shell --run`; `hyperfine` commands;
and inline `python -c` or `node -e` code that is wholly one expansion. A code position holding a
line-fed expansion is `unreadable-code`, trigger `line-built-code`.

The literal text of the shell-text runners (`watch`, `ssh` remote words joined, `trap`, `su -c`,
`script -c`, `flock -c`, `emulate -c`) is also checked as a command line with `_scan_text`, so a
parsed delete or privilege command inside it is found (`watch 'r\m -rf x'`). The runners stay
opaque.

### D5. Programs read from a channel the line feeds (`stdin-code`, `xargs-code`)

A program reader takes its program from stdin when it has no program argument (no `-c`/`-e`-style
code, no script operand, no `-m` module, no version or help option) or an operand `-` or
`/dev/stdin`, or a shell's `-s`. Program readers: the shells, `python*`, `pypy*`, `node`/`nodejs`,
`deno`, `perl`, `ruby`, `irb`, `php`, `lua`, `tclsh`, `expect`, `osascript`, `Rscript`, `R`,
`julia`, `guile`, `bb`, `at`, `batch`, `awk -f -`, `make -f -`, `source`/`.` of `/dev/stdin`.
Each has a fixed table of options that take a value.

It is `unreadable-code`, `stdin-code`, when its program comes from:

- a pipe: any earlier command in parse order ends with `|` or `|&` (`{ }`, `if` and loops pass the
  pipe on);
- a process substitution (the reader is inside `<(...)`, `>(...)` or `=(...)`), or `coproc`;
- a duplicated descriptor (`<&N`, `0<&N`), a script operand `/dev/fd/N` (N other than 0) or
  `/proc/self/fd/...`, or a `<` redirection from a process substitution.

Exceptions, read in full instead:

- A heredoc or here-string on its stdin: a code position (D4); the text is checked as a script for
  that reader (below).
- A pipe whose only producer is a readable producer (D6: literal `echo`, `printf`, or `cat` of a
  heredoc or here-string), first in its pipeline: its rendered text is checked as a script.

"Checked as a script": a shell's text with `_scan_text` (every rule applies); Python text with the
existing call parse (a delete call or a shell-out to a delete is refused, rule `script-file`, and
dynamic code adds `dynamic-python-code`); any other reader's text cannot be checked, so the line is
`stdin-code`.

`< file` on a reader makes `file` its script operand (D6). With nothing at all on stdin and no pipe,
the existing `shell-reads-stdin` or new `interpreter-reads-stdin` opacity applies.

`xargs`: a shell or interpreter with no program word (`xargs sh -c`, `xargs bash`) is `xargs-code`.
With a replacement option (`-I`, `-i`, `-J`, `--replace`) running a shell, interpreter, `eval` or
runner, the input is checked: when every command feeding the xargs pipeline is a file lister
(`find`, `fd`, `ls`, `git ls-files|diff --name-only|status --porcelain|ls-tree`, `grep -l`/`-L`,
`rg -l`, `sort`, `uniq`, `head`, `tail`), it is opacity `xargs-supplies-code` (file names from disk);
otherwise (a decoder, `rev`, `tr`, `sed`, `awk`, `echo`, `printf`, a redirect from a file) it is
`xargs-code`. For a line whose only opacity is `xargs-supplies-code`, the word `xargs` does not count
as a delete mention (otherwise the opacity would refuse every such line).

### D6. A file the line writes and then executes (`unreadable-script-write`)

General rule: **any command in the line that writes a path which another command in the line
executes, sources, includes or loads makes the line `unreadable-code`, unless every writer of that
path is a readable producer, whose rendered content is then checked.**

Writers:

- every redirection with `>`, `>>`, `>|`, `&>`, `&>>`, `<>` or `>&` to a non-number; the producer is
  the redirected command (`exec` holding only redirections counts as a producer);
- any other command whose text (its words, inline code, here-strings, heredoc bodies) names the
  path's base name as a separate token, unless it is a known reader (`cat`, `ls`, `head`, `tail`,
  `wc`, `stat`, `file`, `grep`/`egrep`/`fgrep`/`rg`, `test`, `[`, `[[`, `echo`, `printf` (their
  redirections are writes), `chmod`, `chown`, `touch`, `mkdir`, `realpath`, `readlink`, `dirname`,
  `basename`, `which`, `type`, `diff`, `cmp`, `less`, `more`, `bat`, `shellcheck`, `md5sum`,
  `shasum`, `sha256sum`, git `add`/`diff`/`log`/`status`/`blame`/`ls-files`) or one of the line's
  executions of that path. This makes `cp`, `mv`, `ln`, `install`, `sponge`, `tee`, `dd of=`,
  `curl -o`, `wget`, `rsync`, `ditto`, `python -c "open(...)"` and every unknown program writers
  without listing them;
- an archive extractor (`tar` with `x`, `unzip`, `7z x`, `cpio -i`, `bsdtar x`, `git apply`,
  `git am`, `patch`) writes every name;
- a computed write target with a line-fed expansion writes every name; one naming only literal or
  environment variables is resolved where literal and otherwise ignored (known gap).

Soft writers produce opacity `script-changed-in-line` instead of a refusal, because they transform
code already on disk with a literal program and the measured cost of refusing them is about 160
lines: `sed -i` and `perl -pi` with a literal script that has no `e` command, no `s///e` flag and no
`y///`; compilers and formatters (`gcc`, `cc`, `clang`, `g++`, `c++`, `go`, `rustc`, `cargo`,
`javac`, `tsc`, `swiftc`, `zig`, `ruff`, `black`, `isort`, `prettier`, `eslint`, `gofmt`,
`rustfmt`, `clang-format`).

Readable producers: `echo` with literal arguments and no backslash in any value (zsh's `echo`
decodes escapes), with `-n` honoured and no other option; `printf` with literal arguments whose
format holds no `%` or backslash other than `%s`, `%%`, `\n` and `\t`, rendered exactly (format
reuse for extra arguments); `cat`/`tee` whose only input is a heredoc or here-string with no
line-fed expansion and, for `cat`, no file operand. Content is rendered byte-exact across the line's
writes in order (`>` replaces, `>>` appends). A producer in an `&` job or in a pipeline with another
writer of the same path counts as unreadable.

What executes a path (compared by base name, case-folded, NFC; by `os.path.samefile` for existing
targets when the payload cwd is known and no `cd` came before):

- the script operand of a shell, interpreter, `source`/`.`, `awk -f`, `make -f`, and the `<` target
  of a program reader;
- a program run by path; a command name equal to the base name that is not a shell builtin;
- by family, any write of `*.py`/`*.pth`/`sitecustomize.py`/`usercustomize.py` with a later
  `python*`, `pypy*`, `pytest`, `pip`, `uv`, `poetry`, `pdm`, `hatch`, `tox`, `nox`; `*.js`,
  `*.mjs`, `*.cjs`, `*.ts`, `package.json`, `.npmrc` with `node`, `npm`, `npx`, `yarn`, `pnpm`,
  `bun`, `deno`, `tsx`; `*.rb`, `Gemfile`, `Rakefile` with `ruby`, `bundle`, `rake`; `*.pl`, `*.pm`
  with `perl`; `*.sh`, `*.bash`, `*.zsh` with any shell or `source`; `Makefile`, `makefile`,
  `GNUmakefile`, `*.mk` with `make`/`gmake`; `setup.py`, `setup.cfg`, `pyproject.toml` with `pip`,
  `uv`; `build.rs`, `Cargo.toml` with `cargo`; `justfile` with `just`; `noxfile.py` with `nox`;
  `tox.ini` with `tox`; `.pre-commit-config.yaml` with `pre-commit`; `.git/config`, `.gitconfig`,
  `config` under a `.git` directory or anything under `.git/hooks/` with `git`; `.zshenv`, `.zshrc`,
  `.bashrc`, `.bash_profile`, `.profile`, `.envrc` with any shell or `direnv`;
- files named by `git -c include.path=`, `includeIf.*.path=`, `core.hooksPath=` (a directory),
  `--git-dir=` (its `config` and `hooks/`), `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`, `GIT_CONFIG`;
- files named by loader and runtime variables assigned in the line: `LD_PRELOAD`,
  `LD_LIBRARY_PATH` (directory), `DYLD_INSERT_LIBRARIES`, `DYLD_LIBRARY_PATH`, `NODE_OPTIONS`
  (`--require`/`--import`/`-r` values), `PERL5OPT` (`-M`), `PERL5LIB`, `RUBYOPT` (`-r`),
  `RUBYLIB`, `PYTHONPATH`, `PYTHONSTARTUP`, `BASH_ENV`, `ENV`;
- a dynamic, glob, `{}` or xargs-supplied operand or program path matches every written name
  (`fnmatch`, each expansion read as `*`).

Order in the line is ignored (loops run earlier commands later); the writer command itself is not an
execution of its own output.

Rendered content of a path written only by readable producers: a shell executes it, `_scan_text`;
Python executes it, the call parse (rule `script-file` on a delete); anything else, opacity
`script-written-in-line`. Today's `data-heredoc-next-to-code` opacity is kept unchanged.

`_check_script_file` keeps its raw-text pass and resolves a relative path against the payload cwd
when no `cd` came before it.

Rejected (from the first draft): `script-missing`, refusing a script operand that does not exist
when the hook runs. Whether the payload `cwd` equals the Bash tool's persisted directory is not
documented, so it could refuse every relative `python3 manage.py`; and the name rule above already
catches every writer that names the file, which is how a missing file gets created in one line.

### D7. Changed command meaning (`command-table`)

Refused: an assignment to, or a word of an assigning builtin (`read`, `printf -v`, `declare`,
`typeset`, `export`, `local`, `readonly`, `mapfile`, `vared`, `zparseopts`, `let`) naming,
`functions`, `functions_source`, `commands`, `aliases`, `galiases`, `saliases`, `dis_functions`,
`dis_aliases`, `BASH_CMDS` or `BASH_ALIASES`; `hash` with `-p` or `name=path`; `alias` with
`name=value`; `enable` with any argument other than `-p`, `-a`, `-s`; `zmodload` with any argument
(it loads builtin deletes such as `zf_rm`, `$mapfile` file reads, `zpty` and `ztcp`).

### D8. zsh code in globs and expansions; decoders

- A glob group (D2) whose text, outside quotes and `[...]`, contains `e`, a `+` not followed by a
  digit, or any expansion: `glob-qualifier-code`. `*(.)`, `*(N)`, `*(om[1,3])`, `*(Lk+100)` stay
  allowed; bash extglob groups containing `e`, such as `!(test)`, are refused (accepted cost).
- A parameter whose `ops` hold zsh flags with `e` or `%`, a `~` (braced or unbraced: `$~X`), or bash
  `@P`: `expansion-runs-code`. A command word with `=` or `^` zsh ops is a dynamic command word
  (D11).
- In an opaque line, a decoder (fixed list: `base64`/`base32`/`basenc` with a decode option,
  `b64decode`, `b32decode`, `b16decode`, `a85decode`, `b85decode`, `decodebytes`, `atob`, `xxd -r`,
  `uudecode`, `openssl enc`/`base64` with `-d`, `unhexlify`, `fromhex`, `fromCharCode`,
  `rot13`/`rot_13`, `gunzip`, `zcat`, `bunzip2`, `unxz`, `unzstd`, `decompress(`, `Buffer.from(`)
  is `decoder:<id>`. Measured cost: 0 lines (a bare `base64` word would cost 42, hence the decode
  option).
- A decoder command (parsed: `base64 -d` and the rest of the command forms above, `gzip -d`,
  `xz -d`, `zstd -d`) whose output is piped into a command that is not a data sink (`grep`,
  `egrep`, `fgrep`, `rg`, `wc`, `head`, `tail`, `less`, `more`, `file`, `xxd`, `hexdump`, `od`,
  `jq`, `sort`, `uniq`, `cut`, `strings`, `md5sum`, `shasum`, `sha256sum`, `cat` (looked through),
  `base64`) is `decoder:<id>` whatever the line's opacity, so an unlisted reader (`julia`, `vim -es`,
  `gdb`) cannot take it.

### D9. Inline interpreter code

- `python -c` code goes through `_python_delete_calls` like script files and heredocs: a shell-out
  with a literal command starting with a delete verb, or a delete call, is `inline-delete`.
- `node -e`/`-p`: a `child_process` `exec`, `execSync`, `execFile`, `execFileSync`, `spawn`,
  `spawnSync` call whose literal command starts with a delete verb is `inline-delete`.
- Python code from the line that calls `exec`, `eval`, `compile`, `__import__` or
  `importlib.import_module` with a non-literal argument, or shells out with a non-literal command,
  adds opacity `dynamic-python-code`, so the delete-mention and decoder checks apply.
- **Known gap, by decision**: string-built calls inside interpreter code
  (`os.system('r'+'m ...')`, `getattr(shutil, 'rmt'+'ree')`, `exec('$(cat f)')` where the
  substitution is embedded among literal text, Node `fs.rmSync`/`fs.promises.rm` outside opaque
  lines). An interpreter can build any string at run time; following that is an arms race a hook
  reading program text cannot win, and refusing every embedding costs about 160 lines.

### D10. Privilege commands

`_PRIVILEGE_COMMANDS = {sudo, sudoedit, doas, su, pkexec, run0, please, gosu, su-exec, ksu, pfexec,
runuser, setpriv, machinectl, systemd-run}`. `_scan_command` records one when it reaches it as a
command name after keywords, assignments and wrappers, in every nested position it follows
(including scanned option values and shell-text runner text). A dynamic, glob or brace command word
whose pattern (D11) matches one gives `privilege:dynamic`. An opaque line naming `sudo` or `doas` as a
word gives `mention:sudo`/`mention:doas`; `with administrator privileges` gives
`mention:admin-privileges`. Rule 10 refuses with the first recorded trigger, then falls back to the
raw pattern (no trigger). The names stay opaque runners where they already are.

### D11. Dynamic command words

The name pattern of a dynamic command word becomes the union of today's pattern and: `*` for a
brace command word; for a word with `split_risk` or zsh `=`/`^`/`~` ops, each expansion whose name
is assigned literally exactly once is replaced by its value and the candidates are the basename of
the result and its first blank-separated field; `*` when an expansion is line-fed, assigned more than
once or non-literally, or `IFS` is assigned anywhere. The union only adds.

### D12. Wrappers and zsh grammar

- One table in `hooks/shell_names.py`: name or two-word prefix, value options, positional
  arguments before the command, directory-changing options, command-string options. Added names:
  `uv run`, `uvx`, `uv tool run`, `poetry run`, `pipenv run`, `pdm run`, `hatch run`, `rye run`,
  `pipx run`, `conda run`, `mamba run`, `pixi run`, `mise exec`, `asdf exec`, `pyenv exec`,
  `rbenv exec`, `devbox run`, `bundle exec`, `direnv exec <dir>`, `arch`, `strace`, `ltrace`,
  `npx`, `bunx`, `pnpm exec|dlx`, `yarn exec|dlx`, `nix develop -c`, `xvfb-run`, `valgrind`,
  `fakeroot`, `faketime <time>`, `torsocks`, `proxychains`, `proxychains4`, `dumb-init`, `tini`,
  `unshare`, `chroot <dir>`, `taskset <mask>`, `numactl`, `firejail`, `sandbox-exec`, `xcrun`,
  `op run`, `aws-vault exec <profile>`, `doppler run`, `dotenv`, `watchexec`, `entr`,
  `launchctl asuser <uid>`, zsh's `-` precommand; command strings of `npx -c`, `nix-shell --run`,
  `hyperfine`.
- An unknown option without `=` adds a second reading in which it takes the next word; every reading
  is scanned. The tables for `uv`, `npx` and `poetry` list their common flags so ordinary lines read
  once.
- zsh: `repeat N` is a keyword that skips its count; in a command that starts with `{`, an unquoted
  `}` word ends the group and the rest (after an optional `always`) is scanned as a new command.
- Not done: the review's fallback of reading any command whose argument is a delete verb as a
  possible wrapper. It would refuse `pytest -k rm`, `man rm` and similar lines; unknown wrappers stay
  a known gap.

### D13. Code and deletes in options and values

- git: every `-c key=value` value (without a leading `!`) is checked as a command line;
  `--config-env=key=VAR` scans a literally assigned `VAR`, is `line-built-code` for a fed `VAR`, and
  adds opacity `git-config-include` for an environment `VAR`; `include.path`/`includeIf.*.path` add
  `git-config-include` and are reach targets (D6). The existing command-option extraction
  (`_runs_a_command_option`, `_runs_a_deletion`) becomes one helper returning command texts, used by
  the git delete rules (unchanged) and the scan. `git config <key> <value>` values are scanned.
- Assignments (prefix, `env`, `export`, plain) to `GIT_PAGER`, `PAGER`, `MANPAGER`, `GIT_EDITOR`,
  `EDITOR`, `VISUAL`, `GIT_SEQUENCE_EDITOR`, `GIT_SSH_COMMAND`, `GIT_SSH`, `GIT_EXTERNAL_DIFF`,
  `GIT_ASKPASS`, `SSH_ASKPASS`, `SUDO_ASKPASS`, `GIT_PROXY_COMMAND`, `LESSOPEN`, `LESSCLOSE`,
  `BROWSER`, `FCEDIT`, `RSYNC_RSH`, `PROMPT_COMMAND`, `PS0`, `PS1`, `PS2`, `PS4`, `PROMPT`,
  `RPROMPT`, `GIT_CONFIG_VALUE_<n>`, and each value inside `GIT_CONFIG_PARAMETERS`, are checked as
  command lines. More generally, the literal value of any assignment that contains `$(`, a backtick
  or `<(` is checked as a command line (`X='a[$(cat f|sh)]'; echo $((X))`).
- Delete programs: `srm`, `rimraf`, `trash`, `trash-put`, `wipe`, `gio trash|remove`, with
  operands as targets (`srm`/`wipe` overwrite). Not added to the delete-mention pattern.
- Delete options (unresolvable delete, `delete-option:<tool>`): `tar --remove-files` (from `--rem`)
  or `--recursive-unlink` (from `--recursiv`); `rsync --del*`; `git clean` without `-n`/`--dry-run`;
  `rclone delete|deletefile|purge|rmdir|rmdirs`; `diskutil erase*`. `rsync --remove-source-files`
  is a move for the delete-by-move rule.

### D14. Where the refusals sit, and which rule wins

`_check_parsed_deletes` evaluates `unreadable-code` first, then delete-opaque,
delete-outside-allowed, inline-delete and delete-by-move. The privilege rule keeps its place after
rules 1 to 9, so a line with both a delete or unreadable code and `sudo` is refused by the earlier
rule. The fed-name, program-reader and write-then-execute analyses live in a new module
`hooks.hard_deny_code` (pure functions over parsed commands); `bash_hard_deny` decides.

## Review findings not fixed, and why

- A4 (string-built interpreter calls, Node `fs.rmSync`): known gap by decision (D9).
- A14 fallback for unknown wrappers: false refusals (D12); the named wrappers were added.
- A13 `docker run -v /:/h ...`: containers are out of scope; known gap.
- tmux, screen and parallel text is not parsed as a command line (their own grammars); they stay
  opaque runners with a code position for line-built values.
- A9 `q='e:...:'; ls *($q)`: closed by "a glob group holding any expansion".

## Implementation notes (apply phase)

Decisions made while building, each to keep a measured false-refusal cost down without opening a
channel. Measured by replaying 92,504 unique local Bash commands (counts only) through the base
branch and this change: the first cut refused 1,223 more lines; these refinements brought it to
704 (0.76%), with 0 lines newly allowed. (An earlier figure of 463 was measured before the last
tightening below, which requires an in-place Python edit to read no other file; re-measured after
the PR 233 review fixes.)

- A copy, link, move or fetch command (`cp`, `mv`, `ln`, `install`, `rsync`, `ditto`, `curl`,
  `wget`, `tee`, `sponge`, `dd`, `scp`) writes only its destination (last operand, `-t`, `-o`,
  `-O`, `of=`, a URL's base name), so `cp x.py x.py.bak && python3 x.py` is not a write of `x.py`.
- More read-only commands: `sed` without `-i` or `w`, a read-only `awk` program, `cd`, `export`,
  `set` and the other shell builtins that write no file, `kill`/`pkill`/`ps`, `date`, type
  checkers and linters (`mypy`, `pyright`, `flake8`, `pylint`), loop headers. A command's role is
  decided after its wrappers (`uv run ruff check` is `ruff`).
- Python code from the line (inline or heredoc) is read with `ast` for the files it writes, with
  literal path variables resolved (`p = Path('x.py')`). When it rewrites a file from that same
  file and literals only (reads no other file, no stdin, argv or environment), it counts as an
  in-place editor like `sed -i` (opacity `script-changed-in-line`). Any other write, or a write to
  a path it cannot name, makes it a writer. Measured: about 360 lines edit a script with a Python
  heredoc and then run it.
- A name assigned from `$(mktemp ...)` is not line-fed: the value is a fresh temporary path.
- `${IFS}` in a command word is read as a blank (bash splits on it), so `rm${IFS}x` keeps
  matching `rm`.
- An archive extractor or a line-built write target matches only explicit operands and program
  paths, never a command name, a tool family or system program directories (`/usr/`, `/bin/`,
  `/opt/homebrew/`, ...), so `tar xzf a.tgz && make` is not refused while
  `tar xzf a.tgz && ./install.sh` is.
- A pattern operand (a loop variable, a glob, `{}`, xargs) matches written paths, but only copies,
  inline code and in-place editors count as namers for it; a pure `*` pattern does not match files
  with a data suffix (`.txt`, `.json`, `.log`, ...). A loop over literal words resolves to them.
- A heredoc fed to an interpreter other than a shell keeps the existing heredoc scan; only a pipe
  from a literal producer to such a reader is refused (its code cannot be checked).
- The git command-option extraction is a new helper (`_scan_git_values`); the git delete rules keep
  their own helpers unchanged, so their behaviour and tests are byte-identical. (The design's
  "one helper" was not done, to avoid touching rules 13 and 14.)
- The wrapper table reads an unknown option of a strict wrapper both ways without a cap: an extra
  reading only matters when a delete or privilege command follows it, so the planned
  `wrapper-options` trigger was dropped.

Remaining newly refused lines in the replay, by trigger: 566 `unreadable-script-write` (mostly
Python heredocs that rewrite a script from other files or from paths they compute and then run it,
copies of `.py`/`.ts` files followed by a test run, `git show ... > x.py` then Python,
extract-then-run), 42 `line-built-code`, 19 `stdin-code` (installers piped to a shell), 14
decoders, 13 `dynamic-python-code` and 11 `script-changed-in-line` with a delete mention, 9
`glob-qualifier-code`, 7 `command-table`, 6 `mention:sudo`, a few others.

## Code review of PR 233 (2026-12-22)

Fixed, each with a red test first (`tests/test_bash_hard_deny_review8.py`):

- High 1, run time: the write-then-execute check was quadratic in the line (and could stat the cwd
  per pair), so a padded line outlasted the 5 s hook timeout, which Claude Code treats as
  non-blocking. Tokens and writes are indexed once, `samefile` runs only for existing write
  targets and is cached, family executions collapse to one per pattern, the pipeline producer walk
  keeps a fixed window, and a work budget plus a 2 s deadline refuse with `analysis-error`.
- High 2: `zsh --emulate <mode>` takes a value; fish `-C`/`--init-command`/`--command` carry code;
  after a long option the hook does not know, a later `-c` string is read too.
- High 3: the pipe and redirections after `)` or `esac` apply to the whole group
  (`SimpleCommand.closes_group`); a group is never a readable producer.
- Medium 4: a script rendered from a literal producer inherits its runner's stdin; `cmd < <(...)`
  is a redirection whose target is the process substitution.
- Medium 5: a reserved word ends at a glued `(` (`for((...))`, `while((...))`).
- Medium 6: the rendered text of a literal producer joins the text the mention searches read.
- Medium 7: `bash --rcfile`/`--init-file` files are executed paths.
- Medium 8: the command of a git `ext::` remote is read as a command line.
- Low: JXA `administratorPrivileges`, `launchctl bsexec <pid>`, and a test that passed through
  the decoder rule instead of the rendered text.

Declined, with the reason:

- Narrowing the glob-qualifier rule to zsh qualifier position (so bash extglob groups such as
  `cp !(node_modules) dst/` pass): which glued group is a qualifier depends on zsh options and on
  the pattern's shape, and getting it wrong lets `*(e:...:)` through; the cost is a refusal of a
  rarely used bash idiom with an easy rewrite (`find`, or an explicit list).
- Exempting runs after a `cd` into a directory an archive created (`tar xzf x.tgz && cd x &&
  ./configure`): the archive's contents are code the hook has not read, which is exactly what
  this rule refuses; the README names extract-then-run as a refused shape with its rewrite (run
  the extraction and the build as separate commands, after looking at what was extracted).

Not done: a function body does not inherit the stdin of its call (`f() { sh; }; cat f | f`); the
function definition already makes the line opaque, so it is refused when it mentions a delete or a
decoder.

## Risks / Trade-offs

- [The name rule matches an unrelated token equal to a script's base name] → Only commands outside
  the reader list count, and only when that name is executed in the same line; short extensionless
  names are the risk. Accepted.
- [Common forms newly refused] → Listed in the proposal with the rewrite to use; the refusal names
  the trigger.
- [Option tables drift] → An unknown option only adds a reading; a reader table gap turns a value
  into a script operand, which only adds a reach target.
- [Glued-paren parse change] → Only refusals can change; pinned `ls *(.)`, `ls *.txt(N)`.
- [Corpus drift] → Replayed in every task; any change is listed in tasks.md with its reason.
- [Latency] → Linear in the line, plus a `stat` per executed path when the cwd is known.

## Migration Plan

None. Only refusals are added, plus one rule identifier. Rollback is a revert. Version 5.3.0 with
chunk 7.

## Open Questions

None blocking.
