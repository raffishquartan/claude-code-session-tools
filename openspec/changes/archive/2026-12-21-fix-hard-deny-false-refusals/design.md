# Design

## Context

- `src/hooks/bash_hard_deny.py`: `_scan_command` treats a dynamic command word as opaque. It also
  records it as an unresolvable delete, because the name pattern `*` matches every delete verb.
  This is why `CMD=...; $CMD` is refused even when nothing mentions a delete. Every name in
  `_OPAQUE_RUNNERS` (`awk`, `make`, `ssh`, ...) makes the command opaque. `_check_parsed_deletes`
  then refuses an opaque command when the text of the whole line, raw or quote-decoded, matches
  `_OPAQUE_DELETE_MENTION_RE`. Opacity also turns off the scratchpad allowance, and it makes the git
  delete rules (13, 14) search text instead of parsed words.
- `src/hooks/shell_parse.py`: `Word` has `value`, `raw`, `glob_mask`, `tilde` and `brace`.
  `SimpleCommand` has no separator, redirection target or word offset. Commands from `$(...)`,
  backticks, `( ... )`, process substitution, zsh glob qualifiers (read as `( ... )`) and heredoc
  bodies carry a non-empty `subshell`.
- `tests/data/bash_hard_deny_outcomes.json` holds 394 pinned outcomes (289 refused). A search of the
  corpus for `awk`, `make`, `ssh` and `$NAME` command words finds only commands refused by other
  rules (`git push --delete` inside `ssh`, `case` tricks), so no pinned outcome is expected to change.
- The refusal log returns no rows yet. See proposal.md.

## Goals / Non-Goals

**Goals:**
- Allow the five confirmed false refusals listed in proposal.md, each with a test.
- Each new allow is an exact command shape. Programs' options are parsed against whitelists, and
  each shape is documented in the spec with its limits.
- Anything the hook cannot read in full stays refused. Everything outside the three shapes
  behaves as it does today, and the pinned corpus proves it.

**Non-Goals:**
- Closing gaps that pass today (the follow-up gap chunk, plus the three new findings in
  proposal.md).
- Arrays (`"${CMD[@]}"`), quoted `"$CMD"`, a variable used with dynamic arguments, or a variable
  assigned anywhere other than the start of the line.
- Changing the git delete rules' own text search. They change only through read-only `awk` no longer
  being opaque.
- Version bump or changelog release section (5.3.0, set by the later chunk).

## The threat the delete-mention search answers

The mention search is a guard against honest mistakes, not a sandbox. Any opaque runner can already
run a delete without mentioning one: `ssh host-alpha 'echo cm0gLXJmIH4K | base64 -d | sh'` is
allowed today, and so is `make x` with a Makefile the agent wrote earlier with the Write tool. The
withdrawn design was faulted because "a runner can read the parent shell's command line" from the
process table. A runner that does so is running hostile code from its own words or from disk,
which already beats the mention search without any help from the rest of the line. The property
this change must keep is narrower: **text elsewhere in the line must not be able to reach a runner
through any channel the line itself creates.** Those channels are the runner's own arguments and
prefix assignments, variables exported or set in the line, stdin (pipe, here-string, heredoc,
redirect), files written earlier in the line, a changed command meaning (functions, aliases,
`source`), and a nested shell. Shape C closes each of them by whitelist, not by listing ways to
write. As extra hardening, an `ssh` remote command must consist only of read-only companions,
because the remote host may be this machine.

## Decisions

### D0. One meaning of "literal", shared by every shape

A word is literal when the shell passes it to the command as exactly one word with exactly the
hook's value. `_is_literal(word)` is true when the word is not `dynamic`, has no unquoted glob
character, is not a brace-expansion candidate, has no leading unquoted tilde, and its raw text holds
no `$"` (bash's locale translation, which the parser reads as a plain double-quoted string). All
three shapes use this one helper, and the spec gives this definition. Without the brace part,
`awk -F {:,'BEGIN{...}'} '{print}' f` and `uniq {-,Makefile}` pass the option whitelists while the
shell hands the command words the hook never saw (adversarial review 2026-12-22, breaks 1 and 4).

### D1. Parser fields (additive)

- `Word.span: tuple[int, int] | None`: start and end offsets of the word in the text of the parser
  that read it, set in `_Parser.parse_list`. Shape A uses spans only for lines with no subshell,
  substitution or heredoc, so every word comes from the root parser and its offsets index the
  original command.
- `SimpleCommand.terminator: str`: the operator that ended the command (`;`, `&&`, `||`, `|`, `|&`,
  `&`, `\n`, or `""` at the end of the text or before `)`).
- `SimpleCommand.redirects: tuple[tuple[str, Word], ...]`: each redirection operator with its target
  word, in order. Heredoc and here-string operators are included. The fd number before an operator
  is not part of it (`2>&1` gives `(">&", 1)`).

Existing callers ignore the new fields. `tests/test_shell_parse.py` gains cases for each field.

### D2. Shape A: fixed command variable, checked by rewriting

`_rewrite_fixed_command_variables(command) -> tuple[str, str] | None` runs only when the hook's
first refusal of the original command is caused by the dynamic command word alone. That means rule
`delete-outside-allowed` with triggers `(dynamic-command-word,)`, or rule `delete-opaque` whose
opacity triggers are exactly `(dynamic-command-word,)`. Any other refusal is returned unchanged, so
only refusals caused by the variable can change.

Conditions, all on parsed words:

1. The line parses. Every command has an empty `subshell`. No command has `arithmetic`,
   `defines_function`, `has_heredoc` or a here-string. No word value contains `$[` (bash's old
   arithmetic form, which the parser reads as text).
2. The first simple command holds only assignment words, and its terminator is `;`, `&&` or `\n`.
   Each resolvable assignment is `NAME=value`, where the word's raw text starts with `NAME=`, so a
   quoted name such as `"CMD"=x`, which is not an assignment, does not count. `NAME` matches
   `^[A-Za-z][A-Za-z0-9_]*$` (which excludes `_`, whose value is the last argument of the previous
   command) and is not in `_SHELL_MANAGED_NAMES` (D5). The word is literal (D0) apart from the
   tilde test, and `value` matches `^[A-Za-z0-9_.:/,%@+-]+( +[A-Za-z0-9_.:/,%@+-]+)*$` (no `=`: an
   expansion result is never an assignment, so a value like `A=./x` would run the program `./A=./x`
   while the hook read it as an assignment; review finding 5). `_OPAQUE_DELETE_MENTION_RE` must not
   match the value. A name assigned twice means no resolution.
2a. **No shell-managed name is assigned anywhere in the line**: no assignment word in any position
   (leading block, prefix, assignment-only command) and no `for` loop variable may name a member of
   `_SHELL_MANAGED_NAMES`. `IFS` is the one that matters most: `CMD=rm_-rf_x; IFS=_; $CMD` would
   split into a delete in bash, and the mention test cannot see it because `_` is a word character
   (review finding 2). Assignment-only commands after the first are not allowed at all.
3. Use sites are words whose raw text is exactly `$NAME` or `${NAME}` for a resolvable `NAME`. A
   use site must be the command word: the first word after `_KEYWORDS`, with no prefix assignment.
4. Every other word of every other command is literal (D0).
5. `NAME` does not occur as a whole token (`(?<![A-Za-z0-9_])NAME(?![A-Za-z0-9_])`) in the parsed
   value of any word outside the leading assignment and the use sites. This defeats every quoting
   trick, because it reads quote-removed values. For example, `printf -v "C""MD"` reads as `CMD`,
   `read C''MD` as `CMD`, `export C\MD=rm` as `CMD=rm`, `eval "C""MD=rm"` as `CMD=rm`, and
   `declare -n r=C"MD"` as `r=CMD`. Each of them, and any `for CMD in`, `unset CMD` or `{CMD}>f`,
   is caught.
6. Every other command's name, after `_KEYWORDS`, is one of: the header keywords `for` (with a loop
   variable other than `NAME` and not shell-managed), `in`, `done`
   or `fi`, one of `echo`, `true`, `false` and `pwd`, or a name not in `_SHELL_BUILTINS` (D5). This
   excludes `read`, `printf`, `declare`, `export`, `eval`, `source`/`.`, `cd`, `trap`, `exec`,
   `command`, `builtin`, `select`, `case`, `time`, `coproc`, zsh's `vared`, `zparseopts`,
   `autoload`, `emulate` and every other builtin that runs in the shell process.
7. The resolved first word of each value also satisfies 6.

The rewrite then replaces each use site's span with the value: once unquoted (bash, or zsh with
`SH_WORD_SPLIT`), and once single-quoted (zsh's default: one word, which no program is named).
Each rewritten text must parse with no opacity at all (`_scan_whole(...).opaque` is false), so a
value that names `sudo`, `ssh`, `bash`, `awk` or any other opaque runner stays refused. Then
`check_command_detailed` runs on each rewrite, with every rule. The first refusal is returned; if
neither refuses, the command is allowed. Because the value's character set has no shell syntax,
the unquoted rewrite yields exactly the words bash would produce. Raw-text rules (sudo, curl, gh,
telemetry, opentabs) and the git rules see the resolved command. The rewrite has no use sites, so
it cannot recurse.

When the rewrite is opaque, the original refusal (`delete-outside-allowed`,
`dynamic-command-word`) is returned. A test pins that rule for `CMD="sudo ls"; for i in 1; do $CMD;
done`, because rule 10's pattern misses `sudo` after `do` today and the opacity test is the only
guard (review finding 10).

zsh does not split an unquoted `$CMD` unless `SH_WORD_SPLIT` is set, so on zsh the motivating loop
runs a command named by the whole value and fails with "command not found". Allowing it is harmless
(the unsplit rewrite is checked too); the spec and README say so and point to a function or an array
for zsh.

Rejected: appending the resolved command to the text instead of rewriting it in place. That loses
the cwd and link-or-move context of rules 1 to 3, and a trailing backslash could join the appended
line to the last command.

### D3. Shape B: read-only awk

In `_scan_command`, a command named `awk`, `gawk`, `mawk` or `nawk` that is not run by `xargs`
does not add `opaque-runner:*` when `_awk_is_read_only(args)` holds. Every word it reads, options
and their values included, must be literal (D0): a brace word after `-F` or a glob as the program
would hand awk a program the hook never saw.

- Options are read until the program, from this whitelist only: `-F` followed by a literal word that
  is non-empty and does not start with `-`; `-F<sep>`; `-v` followed by a literal word matching
  `^[A-Za-z_][A-Za-z0-9_]*=`; `-v<name>=<value>`; and `--`. Any other word starting with `-` (such as
  `-f`, `-fFILE`, `--file=`, any `--long` option or abbreviation, `-W`, `-e`, `-i`, `-l`, `-E` or
  `-b`) means not read-only.
- The program is the next word. It must be literal, non-empty and not start with `-`. Its value
  must not contain `system`, `getline`, `|`, `>`, `@` or a backslash followed by a newline. These
  are the only ways awk runs a program or writes a file: `system()`, pipes to and from commands
  (including gawk `|&` and `/inet` coprocesses), output redirection, gawk's indirect calls,
  `@load` and `@include`, and identifiers split across lines. The test reads the quote-removed
  value, so `'sys'"tem"` and `$'\x73ystem'` are caught. Refusing `>` and `|` also refuses
  comparisons and `||`. That over-refusal is safe and accepted.
- Every later word must be literal and must not start with `-`, except a lone `-` (stdin). Literal
  `name=value` operands are assignments, which awk never runs as code.

Rejected: a list of awk options that read files. That is the blacklist the archived review found
incomplete (`-W exec`, `-fFILE`, `--file=`, long-option prefixes).

### D4. Shape C: out-of-process runner in a read-only line

`_runner_own_words(commands) -> list[str] | None` returns the decoded own words of each runner when
the whole line fits the shape. `_check_parsed_deletes` then searches only those words for a delete
mention, instead of the whole line. Conditions:

1. The line parses. Every command has an empty `subshell` and no `arithmetic`, `defines_function`
   or heredoc. Every word, outside the keywords, is literal (D0). No command has a prefix assignment,
   and no command is assignment-only (an assignment can change what an exported variable such as
   `MAKEFLAGS` tells the runner; review finding 8).
2. Every command, after `_KEYWORDS` (and `fi`/`done` alone), is a runner or a companion as listed
   below.
3. **No runner follows a pipe anywhere earlier in the line.** If any command before a runner, in
   parse order, ends with `|` or `|&`, the shape does not hold. The parser flattens `{ }`, `if`,
   loops and `case`, so the previous command's terminator is not enough:
   `echo TEXT | { true; make shell; }` gives make a previous terminator of `;` while the group's
   stdin is the pipe (review finding 3). Refusing every runner after any pipe over-refuses
   `git log | grep x; make test`, which is accepted.
4. **No command anywhere in the line has a here-string, a heredoc or a stdin redirection**, so a
   redirect on a closing keyword (`{ true; make shell; } <<< '...'`, `... } < f`, `done < f`) also
   fails the shape.
5. Output redirections on any command are only `>`, `>>`, `&>`, `&>>` and `>|` to exactly
   `/dev/null`, and `>&` to a digit or `-`. Anything else, `>&file` and every `<&` included, means the
   shape does not hold.
6. The scan's opacity is exactly the runners' `opaque-runner:ssh|make|gmake` entries.

Runners, each with whitelisted options only:

- `ssh`: grouped flags from `46AaCKknqTtvXxYy`; `-p`, `-l` or `-i` with a value (separate or glued);
  then a host that does not start with `-`, then at least one command word. No word after the host
  may start with `-`, because OpenSSH also parses options after the host
  (`ssh -G host-alpha -o ProxyCommand=echo` reports the proxy command; review finding 9). Not
  allowed: `-o`, `-F`, `-J`, `-E`, `-S`, `-L`, `-R`, `-D`, `-W` and anything else. The remote command is the command words
  joined by spaces, as ssh sends it. It must parse, and each of its simple commands must be a
  companion (rules 1 to 3 apply to it too).
- `make`, `gmake`: `-k`, `-s`, `-n`, `-B`, `-i`, `--no-print-directory`, `-j`, `-j<N>`, `-j <N>`,
  `-C <dir>`, and targets matching `^[A-Za-z0-9_./-]+$` that do not start with `-`. Not allowed:
  `-f`, `--eval`, `-e`, `VAR=value` overrides and anything else.

Companions (no file writes, no code execution, options whitelisted):

- `echo` (any literal words), `true`, `false`, `pwd`, `cd <one literal operand, not ->`.
- `grep`/`egrep`/`fgrep`: flags `-i -v -c -n -l -L -h -H -o -q -s -w -x -E -F -G -P -r -R -I -a`, a
  hyphen followed by digits, `-e/-f/-m/-A/-B/-C` with a value, `--color[=WHEN]`, `--include=`,
  `--exclude=`, `--exclude-dir=`.
- `head`/`tail`: `-n N`, `-nN`, `-N`, `-c N`, `-q`. `wc`: `-l -w -c -m -L`. `cut`: `-d X -f L -c L -b L`
  (value separate or glued). `tr`: `-d -s -c -C`. `sort`: `-n -r -u -h -V -f -b -k K -t X` (not `-o` or
  `--compress-program`). `uniq`: `-c -d -u -i` and at most one operand, because a second operand is
  written. `ls`: flags from `laAhtrSR1dF`. `cat`: `-n`.
- `git` with no global options except `--no-pager`, followed by `log` with `--oneline -n N -N
  --max-count=N --graph --decorate --all --no-merges --reverse --first-parent --abbrev-commit -i
  --format= --pretty= --author= --since= --until= --grep= --date=` (not `--output`, `-p`, `--ext-diff`
  or `-c`) and revision or path operands that do not start with `-`. Or followed by `status` with
  `-s --short -b --branch --porcelain`.
- read-only `awk` (D3).

The runners' opacity still turns off the scratchpad allowance. The shape has no deletes anyway,
because no companion deletes.

Rejected: the archived design's list of read-only runners and commands without option whitelists
(`git -c core.pager=...`, `git grep -O...`, `git log --output=`, `sort --compress-program`, and
`printf -v` feeding `let`). Rejected too: a list of write mechanisms (redirects, `tee`, `dd`, `sed w`,
`python -c open`), which was the archived write-then-run fault.

### D5. Two fixed name lists

- `_SHELL_BUILTINS`: every builtin and reserved word listed in the bash 5.2 manual and in zsh 5.9's
  `zshbuiltins`, `zshmodules` (every module distributed with zsh) and `zshmisc` (reserved words and
  precommand modifiers, `-` included). The constant is written by hand from those manuals, which
  its comment cites. A test asks each installed shell for its own list (`compgen -b -k` in bash;
  `${(k)builtins} ${(k)reswords}` in zsh after loading every module it ships) and fails if any name
  is missing from the constant. The test is skipped for a shell that is not installed. The macOS
  system bash is 3.2, a subset of 5.2.
- `_SHELL_MANAGED_NAMES`: every variable listed in the "Shell Variables" section of the bash manual
  and the "Parameters Set By The Shell" and "Parameters Used By The Shell" sections of `zshparam`
  (for example `REPLY`, `MAPFILE`, `OPTARG`, `OPTIND`, `PWD`, `OLDPWD`, `IFS`, `PATH`, `RANDOM`,
  `SECONDS`, `LINENO`, `BASH_REMATCH`, `COPROC`, `PIPESTATUS`, `MATCH`, `match`, `reply`, `argv`,
  `status`), plus the names each installed shell reports at start-up (`compgen -v` in
  `env -i bash --norc`, `${(k)parameters}` in `zsh -f`). The same kind of test checks those names.

Defence in depth: a builtin missing from `_SHELL_BUILTINS` could still change `NAME` only by naming
it literally (D2.5 catches that), or by being `NAME`'s fixed target (`_SHELL_MANAGED_NAMES`), or
through computed arguments (D2.4 forbids them).

## Risks / Trade-offs

- [User functions or aliases from the shell snapshot change what a name does] → The hook already
  trusts command names. A rewritten `ccst` is checked exactly as a literal `ccst` would be. This is
  documented as a limit.
- [zsh `command_not_found_handler` receives an unsplit value] → The user's own configuration.
  Documented.
- [Runners read hostile code from disk (Makefile, `~/.ssh/config` ProxyCommand) or the remote host]
  → That code can delete without the line's help, and `make x` or `ssh host ls` alone is allowed
  today. Not made worse. Documented.
- [Whitelists refuse common harmless forms (`awk '$3 > 5'`, `make test > log.txt`,
  `ssh -o BatchMode=yes`)] → They stay refused only when the line also mentions a delete, which is
  today's behaviour. The lists can grow once the refusal log shows what occurs.
- [Parser offsets are wrong for nested parsers] → Shape A requires a line with no nested parser
  (D2.1). A test asserts that every use-site span indexes `$NAME` or `${NAME}` in the original.

## Deferred to chunk 8 (the gap chunk)

All allowed today, not changed here, and outside this change's scope:

- zsh glob qualifiers run code: `ls *(e:'...':)`.
- Rule 10 misses `sudo` after a keyword or wrapper (`do sudo`, `nohup sudo`, `env sudo`, `time sudo`,
  and the unknown-wrapper forms below).
- Encoded payloads to any opaque runner (`... | base64 -d | sh`).
- zsh `functions[NAME]='...'` assignment defines a function (`functions[ls]='...'; ls`).
- Unknown wrappers in front of a delete or `sudo`: `uv run`/`uvx`, `bundle exec`, `poetry run`,
  `direnv exec`, `arch`, `strace`, `ltrace`, `npx`.
- bash 4+ `BASH_CMDS[ls]=/bin/rm; ls` (not confirmable here: only bash 3.2 is installed).

## Follow-up after the PR 232 code review (2026-12-22)

Fixed in this change, for lines that only the new shapes allowed:

- C1: a backslash-newline (also after `$`), a carriage return or another control character in the
  line stops every shape from applying (`text_admits_shapes`). The parser reads
  `$\<newline>'...'` as plain text, while the shell decodes it as ANSI-C text.
- C2: an unquoted `(` (a zsh glob qualifier such as `/(e:'code':)`, or an extended pattern) is read by
  the parser as a subshell. Every shape now refuses a line with any subshell, and that includes awk
  through the next item. Quoted parentheses inside awk programs stay allowed.
- I1: a read-only awk is not opaque only when the whole line is a read-only line: every command is
  a read-only companion or a whitelisted runner, with the runner rules (`line_is_read_only`). Its
  output can then reach nothing that runs code or writes a file. As a result
  `find ... -exec awk ...` and `awk ... ; rm <scratchpad>/x` are opaque again. In the variable shape,
  only a read-only companion may read the output of a pipe.
- I2: in the variable shape, a value that names `sudo` or `doas` as a word is refused, because an
  unknown wrapper (`uv run sudo ls`) would hide it from rule 10 and from the opacity test.
- M1: the variable shape requires that the whole line, raw and quote-decoded, mention no delete,
  so delete text in the use site's arguments (`$CMD -c alias.x='!rm ...'`) is refused.
- M2: `ssh -A`, `-K`, `-X` and `-Y` were removed from the whitelist.
- M3: an ssh remote command with `^` or `%` is refused (non-POSIX login shells).
- M4: `PREFIX_KEYWORDS` and `ASSIGNMENT_RE` live once in `hooks.shell_names`.

Deferred to chunk 8 (allowed on the base branch too, so not newly allowed here):

- C1 and C2 in the parser itself: `$\<newline>X`, `$\<newline>'\x72m'` and zsh glob qualifiers in
  lines that use no shape (`ls /(e:'...':)`, `make test; $\<newline>X -rf ...`).
- I1 root gaps: an interpreter reading stdin (`... | python3`, `node`), `xargs <shell> -c`, and a
  script written then run in the same line, with `echo` or `printf` as the writer.
- I2: rule 10 is a raw-text pattern. Decide `sudo`/`doas` from parsed words.
- M1: gaps the written-out form inherits: `git -c alias.X='!cmd'`, `tar --remove-files`,
  `rsync --delete`, `srm`, `find -execdir`, `npx rimraf`, `git clean -fdx`.
- A dynamic command word glued to a control character (`$CMD<CR>`) is allowed when the line
  mentions no delete.

## Migration Plan

None. Behaviour changes only by allowing more commands. Rollback is a revert.

## Open Questions

None blocking. The gaps found are listed above under "Deferred to chunk 8".
