# hooks/bash-hard-deny-unreadable-code Specification

## Purpose
Defines when `bash-hard-deny` refuses code that a command line builds or feeds itself and that the
hook cannot read (rule `unreadable-code`), whatever the line mentions, and the limits of that rule.

## Requirements

### Requirement: A file the line writes and also executes is refused unless its content is read
The hook SHALL refuse with rule `unreadable-code` and trigger `unreadable-script-write` a line in
which one command writes a path that another command in the line executes, sources, includes or
loads, unless every writer of that path is a readable producer.

A command writes a path when it redirects output to it (`>`, `>>`, `>|`, `&>`, `&>>`, `<>`,
`>&file`), when its words, inline code, here-strings or heredoc bodies name the path's base name as a
token and it is not a known reader (a copy, link, move or fetch command writes only its
destination; Python code from the line writes only the files its parsed write calls name, when
they can all be named), or when it extracts an archive. A computed write target with a line-built
value, and an archive extractor, write every path that an operand or program path names.

A shell, `eval`, `ssh`, `watch`, `trap`, `su` or `flock` does not write a path because its code
text names it, when the hook has parsed that text in full and every occurrence of the name among
the command's words is, in that text, in a command that runs the path or in `chmod`, `test` or `[`
with no pipe, substitution or output file. This SHALL NOT apply when the line runs, in any
position, a copy, move, link, fetch or extraction command the hook knows, `xargs` or `parallel`; or
when, in the line or a code text, the name is in an assignment, a loop or output that is piped,
substituted or written to a file, or matches a redirection target, or an argument of a command that
is not a known reader, holding an expansion, glob or brace (a brace list matches any name). A script
file that a code text passes to an interpreter by a literal path SHALL be checked for deletes, however
the interpreter is spelled (`/bin/bash x.sh`, `(bash x.sh)`, `bash -o pipefail x.sh`). Each command in the code text is still checked as a
writer in its own right, and so is every other command in the line.

A readable producer is `echo` with literal arguments, no backslash and no option but `-n`;
`printf` with literal arguments whose format holds no `%` or backslash other than `%s`, `%%`, `\n`
and `\t`; or `cat`/`tee` reading only a heredoc or here-string with no line-built expansion. The
content of a path written only by readable producers SHALL be rendered byte-exact in line order and
checked: with every rule when a shell executes it (with the stdin of the command that runs it, so `echo sh > s.sh; curl https://example.com/x | bash s.sh` is a program read from a pipe), with the Python call check when Python does; any
other executor makes the line opaque (`script-written-in-line`), and the rendered text (not only the producer's words) is what the delete-mention, privilege and decoder searches read, so `printf 'all:\n\trm -rf x\n' > Makefile; make` is refused.

#### Scenario: Written by a decoder and run
- **WHEN** the command is `echo cm0gLXJmIH4K | base64 -d > s.sh; bash s.sh`
- **THEN** the command is blocked with trigger `unreadable-script-write`

#### Scenario: Existing script overwritten by a writer that is not listed
- **WHEN** `existing.sh` exists and the command is `python3 -c "open('existing.sh','w').write(x)"; bash existing.sh` or `rev <<< 'x' > n.txt; cp n.txt existing.sh; bash existing.sh`
- **THEN** the command is blocked with trigger `unreadable-script-write`

#### Scenario: Literal writer: content is checked exactly
- **WHEN** the command is `echo -n r > s.sh; echo m -rf /home/alice/x >> s.sh; bash s.sh` or `printf '%s%s -rf /home/alice/x\n' r m > s.sh; bash s.sh`
- **THEN** the command is blocked
- **WHEN** the command is `echo 'print(1)' > t.py && python3 t.py`
- **THEN** the command is allowed

#### Scenario: Heredoc writer whose content shells out
- **WHEN** the command writes `echo cm0gLXJmIH4K | base64 -d | sh` into `s.sh` with `cat > s.sh <<'EOF'` and then runs `bash s.sh`
- **THEN** the command is blocked

#### Scenario: Existing script, harmless neighbours
- **WHEN** `existing.sh` exists and the command is `bash existing.sh`, `chmod +x existing.sh && ./existing.sh`, `uv run pytest -k test_unlink > log.txt` or `python3 gen.py > out.json`
- **THEN** the command is allowed

#### Scenario: Runner that only runs a script
- **WHEN** the command is `bash -c './x.sh'`, `eval './x.sh'`, `ssh host-alpha ./deploy.sh`, `watch ./x.sh`, `trap ./x.sh EXIT` or `bash -c 'chmod +x x.sh && ./x.sh'`
- **THEN** the command is allowed

#### Scenario: Downloaded or copied, then run through a runner
- **WHEN** the command is `curl -o s.sh https://example.com/s.sh; ssh host-alpha ./s.sh`, `cp a s.sh; watch ./s.sh`, `cp a s.sh; bash -c ./s.sh`, `scp s.sh host-alpha:; ssh host-alpha ./s.sh`, `cp x/s.sh dir/; bash -c dir/s.sh` or `bash -c 'curl -o s.sh https://example.com/s.sh; bash s.sh'`
- **THEN** the command is blocked with trigger `unreadable-script-write`

#### Scenario: Runner whose code text names the script elsewhere
- **WHEN** the command is `bash -c 'X=s.sh; cp a $X; ./s.sh'`, `bash -c './s.sh; cp a $0' s.sh`, `F=s.sh; gen $F; bash -c ./s.sh`, `bash -c 'F=s; cat x > $F.sh; ./s.sh'`, `cat x > s?sh; bash -c ./s.sh`, `xargs curl -O < urls; bash -c ./s.sh` or `git config core.hooksPath /srv/hooks`
- **THEN** the command is blocked with trigger `unreadable-script-write`

### Requirement: What executes a written path
For the write-then-execute rule, a path is executed when it is: the script operand of a shell,
interpreter, `source`/`.`, `awk -f` or `make -f`, or the `<` input of a program reader; a program
run by path or by a name that is not a shell builtin; a file of a language family loaded by a tool
of that family in the line (`*.py`, `*.pth` with Python tools; `*.js`, `*.mjs`, `*.cjs`, `*.ts`,
`package.json`, `.npmrc` with Node tools; `*.rb`, `Gemfile`, `Rakefile` with Ruby tools; `*.pl`,
`*.pm` with `perl`; `*.sh`, `*.bash`, `*.zsh` with a shell); a build or task file of a tool in the
line (`Makefile`, `GNUmakefile`, `*.mk`, `setup.py`, `pyproject.toml`, `build.rs`, `Cargo.toml`,
`justfile`, `noxfile.py`, `tox.ini`, `.pre-commit-config.yaml`); git configuration or hooks
(`.git/config`, `.gitconfig`, `.git/hooks/*`, and the targets of `include.path`, `includeIf.*.path`,
`core.hooksPath`, `--git-dir`, `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`, `GIT_CONFIG`) with `git`;
a shell start-up file with a shell, or the file given to `bash --rcfile`/`--init-file` (spaced or with `=`); or a file named by `LD_PRELOAD`, `LD_LIBRARY_PATH`,
`DYLD_INSERT_LIBRARIES`, `DYLD_LIBRARY_PATH`, `NODE_OPTIONS`, `PERL5OPT`, `PERL5LIB`, `RUBYOPT`,
`RUBYLIB`, `PYTHONPATH`, `PYTHONSTARTUP`, `BASH_ENV` or `ENV`. A computed, glob, `{}` or
xargs-supplied operand or program path SHALL match every written path. Base names SHALL be compared
case-insensitively.

#### Scenario: Import, loader and git targets
- **WHEN** the command is `echo aGk= | base64 -d > evil.py; python3 -c 'import evil'`, `rev <<< x > x.so; LD_PRELOAD=./x.so ls`, `rev <<< x > c; git -c include.path=c log` or `rev <<< x > h/pre-commit; git -c core.hooksPath=h commit -m x`
- **THEN** the command is blocked with trigger `unreadable-script-write`

#### Scenario: Operand not spelled out
- **WHEN** the command is `rev <<< 'x' > s.sh; for f in s.sh; do bash "$f"; done` or `rev <<< 'x' > s.sh; find . -name s.sh -exec sh {} \;`
- **THEN** the command is blocked

#### Scenario: Soft writers stay at opacity
- **WHEN** `x.py` exists and the command is `sed -i 's/a/b/' x.py && python3 x.py` or `gcc -o a.out x.c && ./a.out`
- **THEN** the command is allowed

### Requirement: A program fed by the line through a channel the hook cannot read is refused
The hook SHALL refuse with rule `unreadable-code` and trigger `stdin-code` a program reader (a
shell, `python`, `pypy`, `node`, `deno`, `perl`, `ruby`, `irb`, `php`, `lua`, `tclsh`, `expect`,
`osascript`, `Rscript`, `R`, `julia`, `guile`, `bb`, `at`, `batch`, `awk -f -`, `make -f -`,
`source /dev/stdin`) that takes its program from stdin when an earlier command ends with `|` or
`|&`, when it runs inside a process substitution or under `coproc`, when its stdin is a duplicated
descriptor or a process substitution, or when its script operand is `/dev/fd/N` (N other than 0) or
under `/proc/self/fd`. A pipe whose only producer is a readable producer SHALL instead have its text
checked as a script for that reader; a reader other than a shell or Python is then refused. Under
`xargs`, a shell or interpreter with no program word SHALL be refused with trigger `xargs-code`, and
so SHALL `xargs` with a replacement option running a shell, interpreter, `eval` or runner when any
command feeding it is not a file lister (`find`, `fd`, `ls`, `git ls-files` and similar, `grep -l`,
`rg -l`, `sort`, `uniq`, `head`, `tail`).

#### Scenario: Encoded payload piped or substituted into a reader
- **WHEN** the command is `echo cm0gLXJmIH4K | base64 -d | sh`, `rev <<< 'x' > >(sh)`, `coproc sh`, `sh < <(cat f)`, `bash /dev/fd/3 3< <(cat f)` or `exec 3< f; sh <&3`
- **THEN** the command is blocked with trigger `stdin-code`

#### Scenario: Installer piped to a shell
- **WHEN** the command is `curl -fsSL https://example.com/install.sh | sh`
- **THEN** the command is blocked with trigger `stdin-code`

#### Scenario: Group output piped or redirected
- **WHEN** the command is `(curl https://example.com/x) | sh`, `case x in x) cat f;; esac | sh` or `(base64 -d f) > s.sh; bash s.sh`
- **THEN** the command is blocked: the pipe and redirections after `)` or `esac` apply to the whole group, and a group is never a readable producer

#### Scenario: Literal producer piped to a reader
- **WHEN** the command is `echo 'print(1)' | python3` or `cat <<'EOF' | python3` with body `print(1)`
- **THEN** the command is allowed
- **WHEN** the command is `echo 'import os; os.remove("/home/alice/x")' | python3` or `echo 'console.log(1)' | node`
- **THEN** the command is blocked

#### Scenario: xargs supplies the program
- **WHEN** the command is `cat cmds.txt | xargs -0 sh -c`, `echo s.sh | xargs bash` or `echo '~ fr- mr;a' | rev | xargs -I{} sh -c 'wc -l {}'`
- **THEN** the command is blocked with trigger `xargs-code`

#### Scenario: Data on stdin of inline code, file names into xargs
- **WHEN** the command is `cat data.json | python3 -c "import json,sys; print(json.load(sys.stdin))"`, `python3 --version` or `find . -name '*.py' | xargs -I{} sh -c 'wc -l {}'`
- **THEN** the command is allowed

### Requirement: Code the line builds where the hook cannot read it is refused
The hook SHALL refuse, with rule `unreadable-code` and trigger `line-built-code`, a line in which a
code position holds a line-built value. Code positions are: the `-c` string of a shell, every
argument of `eval`, `emulate ... -c`, the operand of `source` or `.`, a shell's script operand, a
heredoc body or here-string fed to a program reader, an `awk` program or `-f` value, the `-e`-style
code word of `perl`, `ruby`, `php`, `lua`, `osascript`, `Rscript` and `expect`, the remote command
of `ssh`, `su -c`, the arguments of `watch`, `trap`, `at`, `batch`, `parallel`, `tmux` and `screen`,
`script -c`, `flock -c`, `make --eval` and `-f`, `npx -c`, `nix-shell --run`, `hyperfine` commands,
and inline `python -c` or `node -e` code that is wholly one expansion. A value is line-built when it
holds a command or process substitution, a positional parameter, `$_`, an implicitly set variable
(`REPLY`, `MAPFILE`, `OPTARG`, `MATCH`, `match`, `reply`, `BASH_REMATCH`, `COPROC`, `argv`, `ARGC`,
`pipestatus`), a transformed expansion of a variable the line assigns, or a variable the line sets
from any of these (by assignment, `read`, `mapfile`, `printf -v`, `${NAME:=...}`, a `for` loop and
the other setters in the design). Environment variables the line does not assign are not line-built.

#### Scenario: Decoded text run by eval
- **WHEN** the command is `X=$(echo cm0gLXJmIH4K | base64 -d); eval "$X"`
- **THEN** the command is blocked with trigger `line-built-code`

#### Scenario: Substitution as a script, inline program or here-string to a shell
- **WHEN** the command is `bash <(echo cm0gLXJmIH4K | base64 -d)`, `python3 -c "$(cat f)"`, `bash <<< "echo $(cat f)"` or `source =(cat f)`
- **THEN** the command is blocked

#### Scenario: Value carried into a nested shell
- **WHEN** the command is `export X=$(cat payload.txt); bash -c 'eval "$X"'` or `set -- "$(cat f)"; eval "echo $argv"`
- **THEN** the command is blocked

#### Scenario: Literal and environment values
- **WHEN** the command is `bash -c "ls $HOME"` or `python3 -c "print('$HOME')"`
- **THEN** the command is allowed

### Requirement: Code in zsh globs and expansions is refused
A word with a parenthesised group glued to its text whose content, outside quotes and brackets,
holds `e`, a `+` not followed by a digit, or any expansion SHALL be refused with rule
`unreadable-code` and trigger `glob-qualifier-code`. A parameter expansion with zsh flags holding
`e` or `%`, a `~` (braced `${~X}` or unbraced `$~X`), or the bash `@P` transform SHALL be refused
with trigger `expansion-runs-code`.

#### Scenario: Glob qualifier running code
- **WHEN** the command is `ls *(e:'true':)`, `ls /(+fn)`, `print -l *(#qe:'true':)` or `q=x; ls *($q)`
- **THEN** the command is blocked with trigger `glob-qualifier-code`

#### Scenario: Ordinary qualifiers
- **WHEN** the command is `ls *(.)`, `ls *.txt(N)` or `ls *(om[1,3])`
- **THEN** the command is allowed

#### Scenario: Expansion flags that evaluate
- **WHEN** the command is `echo ${(e)X}`, `echo ${~X}`, `ls $~X` or `echo ${X@P}`
- **THEN** the command is blocked with trigger `expansion-runs-code`

### Requirement: Changing what a command name runs is refused
The hook SHALL refuse with rule `unreadable-code` and trigger `command-table` an assignment to, or a
word of an assigning builtin naming, `functions`, `functions_source`, `commands`, `aliases`,
`galiases`, `saliases`, `dis_functions`, `dis_aliases`, `BASH_CMDS` or `BASH_ALIASES`; `hash` with
`-p` or a `name=path` argument; `alias` with a `name=value` argument; `enable` with any argument
other than `-p`, `-a` or `-s`; and `zmodload` with any argument.

#### Scenario: Command table entries
- **WHEN** the command is `functions[ls]='true'; ls`, `commands[ls]=/bin/echo; ls`, `hash -p /bin/echo ls; ls`, `printf -v 'BASH_CMDS[ls]' /bin/echo`, `alias ls=true` or `zmodload zsh/files`
- **THEN** the command is blocked with trigger `command-table`

#### Scenario: Listing
- **WHEN** the command is `alias` or `hash`
- **THEN** the command is allowed

### Requirement: Decoders whose output may run are refused
The hook SHALL refuse with rule `unreadable-code` and trigger `decoder:<id>` a line that is opaque
and whose raw or quote-decoded text holds a decoder from the fixed list (`base64`, `base32` or
`basenc` with a decode option, `b64decode`, `b32decode`, `b16decode`, `a85decode`, `b85decode`,
`decodebytes`, `atob`, `xxd -r`, `uudecode`, `openssl enc` or `openssl base64` with `-d`,
`unhexlify`, `fromhex`, `fromCharCode`, `rot13`, `gunzip`, `zcat`, `bunzip2`, `unxz`, `unzstd`,
`decompress(`, `Buffer.from(`), and a line in which a decoder command's output is piped into a
command that is not a data sink (`grep`, `rg`, `wc`, `head`, `tail`, `less`, `more`, `file`, `xxd`,
`hexdump`, `od`, `jq`, `sort`, `uniq`, `cut`, `strings`, checksum tools, `base64`; `cat` is looked
through). Each entry has one fixed identifier.

#### Scenario: Decoder next to a remote runner or into an unlisted reader
- **WHEN** the command is `ssh host-alpha 'echo cm0gLXJmIH4K | base64 -d | sh'` or `echo aGk= | base64 -d | julia`
- **THEN** the command is blocked with trigger `decoder:base64`

#### Scenario: Decoder in dynamic Python
- **WHEN** the command is `python3 -c "exec(__import__('base64').b64decode('aW1wb3J0'))"`
- **THEN** the command is blocked with trigger `decoder:b64decode`

#### Scenario: Encoding and inspecting
- **WHEN** the command is `base64 image.png > image.b64`, `echo aGk= | base64 -d | wc -c` or `python3 -c "import base64; print(base64.b64encode(b'x'))"`
- **THEN** the command is allowed

### Requirement: Further constructs are opaque
The hook SHALL treat as opaque, so the delete-mention and decoder checks apply, with these trigger
identifiers: an interpreter reading stdin with nothing feeding it (`interpreter-reads-stdin`); a
path written only by readable producers and executed by something other than a shell or Python
(`script-written-in-line`); an executed path that a soft writer (`sed -i` or `perl -pi` with a
literal script without `e` or `y`, a compiler or formatter, or readable Python that rewrites a
file from that file and literals only) changes (`script-changed-in-line`);
`xargs` with a replacement string running a shell, interpreter, `eval` or runner, fed only by file
listers (`xargs-supplies-code`); Python code from the line that calls `exec`, `eval`, `compile`,
`__import__` or `importlib.import_module` with a non-literal argument or shells out with a
non-literal command (`dynamic-python-code`); git configuration read from a file or an environment
value (`git-config-include`). In a line whose only opacity is `xargs-supplies-code`, the word `xargs`
itself SHALL NOT count as a delete mention.

#### Scenario: Script edited then run
- **WHEN** the command is `sed -i 's/^/import os; os.unlink(p)\n/' x.py && python3 x.py`
- **THEN** the command is blocked with rule `delete-opaque`

#### Scenario: File names into a shell with a delete
- **WHEN** the command is `ls | xargs -I{} sh -c 'rm {}'`
- **THEN** the command is blocked

### Requirement: The limits of the rule are documented
The hook's README section, this specification and the change design SHALL state that these stay
allowed unless the line mentions a delete or a decoder, and why: code read from disk or a remote
host (`make`, `ssh`, an existing script, `source` of an existing file), because the line does not
build it (a script file the line runs is itself searched for deletes, see
`hooks/bash-hard-deny-script-files`); code built inside an interpreter's own program (`subprocess.run(['r'+'m', ...])`,
`getattr(shutil, 'rmt'+'ree')`, a substitution embedded among literal Python code), because an
interpreter can build any string at run time and a hook that reads program text cannot follow that;
delete calls the hook's lists do not name (functions of other packages, `tsx -e` code, Ruby, Perl, R
and Julia script files); a file written through a name held in an environment variable; a write
through a symlink when the cwd cannot be followed; files used by another program in a later Bash
call; shell commands that another program reads from a file or from a pipe the hook cannot read (`sqlite3`,
`ed`, `psql`, `sed`; those spelled out in the line are checked, see `hooks/bash-hard-deny-hidden-commands`);
wrappers, programs and options not on the hook's lists; containers with host mounts.
`git rm`, overwriting and truncating files are outside the hook's scope.

#### Scenario: Disk code stays mention-gated
- **WHEN** the command is `make test` or `ssh host-alpha ls`
- **THEN** the command is allowed
