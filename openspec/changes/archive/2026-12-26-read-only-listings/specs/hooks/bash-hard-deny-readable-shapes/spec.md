## MODIFIED Requirements

### Requirement: Literal means one word the hook has fully read
In every shape below, a literal word SHALL be one with no variable or substitution, no unquoted
glob character, no unquoted brace expansion, no leading unquoted tilde, and no `$"` in its raw
text. `{}` and `-I{}` are literal, because empty braces never expand. One shared helper SHALL decide this for all shapes.

#### Scenario: Brace words are not literal
- **WHEN** the command is `awk -F {:,'BEGIN{system("rm -rf /home/alice/project")}'} '{print}' notes.txt` or `echo 'x: ; rm -rf /home/alice/project' | uniq {-,Makefile}; make x`
- **THEN** the command is blocked

#### Scenario: A glob as the awk program
- **WHEN** the command is `awk * notes.txt; echo rm`
- **THEN** the command is blocked

### Requirement: Every other command is a read-only companion
Every other command SHALL be one of `echo`, `true`, `false`, `pwd`, `cd <dir>`, `grep`, `egrep`,
`fgrep`, `head`, `tail`, `wc`, `cut`, `tr`, `sort`, `uniq` (at most one operand), `ls`, `cat`, `stat`, `du`, `basename`, `dirname`,
`git log`, `git status` (no global option but `--no-pager`), read-only `awk`, or `find` or `xargs` as limited below. Each companion's
options SHALL come from its own whitelist, which excludes options that write or run programs. `echo`, `du`, `basename` and
`dirname` have no such option, so they SHALL take any literal argument. `stat` SHALL take any but short options holding `A` or `H`,
with which zsh's optional builtin sets a variable.

#### Scenario: Companion options that write or run code
- **WHEN** the command is `make test; sort -o out.txt in.txt; echo rm`, `make test; sort --compress-program=x f; echo rm`, `make test; uniq a b; echo rm` or `make test; git -c core.pager=less log; echo rm`
- **THEN** the command is blocked

## ADDED Requirements

### Requirement: A find that only lists is a read-only companion
`find` SHALL be a companion only when every word starting with `-` is a whitelisted test, operator or print action, or the value of
one. `-exec`, `-execdir`, `-ok`, `-okdir`, `-delete` and the `-fprint` family SHALL NOT be whitelisted.

#### Scenario: A listing totalled by awk
- **WHEN** the command is `find . -name '*.md' -print0 | xargs -0 stat -f '%z %N' | awk '{s+=$1} END {print s}'`
- **THEN** the command is allowed

#### Scenario: A find that deletes, runs a program or writes a file
- **WHEN** the command is `find . -name x -delete | awk '{print}'`, `find . -exec rm {} \; | awk '{print}'` or `find . -fprint s.sh | awk '{print}'; echo rm`
- **THEN** the command is blocked

### Requirement: xargs is a read-only companion only around a program that is harmless with any argument
`xargs` SHALL be a companion only with the options `-0`, `-r`, `-t`, `-n`, `-L` or `-P` with a number, and `-I` with `{}`, followed by
one of `stat`, `du`, `basename`, `dirname`, `wc`, `ls`, `cat`, `head`, `tail`, `grep`, `egrep`, `fgrep` or `echo`.

#### Scenario: xargs in a remote command
- **WHEN** the command is `ssh host-alpha 'find . | xargs wc -l'`
- **THEN** the command is blocked, because a runner's own words may not mention `xargs`

#### Scenario: xargs running a program that can write or run code
- **WHEN** the command is `find . | xargs sort | awk '{print}'`, `find . | xargs env stat | awk '{print}'` or `find . | xargs | awk '{print}'`
- **THEN** the command is blocked

#### Scenario: The input names the program
- **WHEN** the command is `echo rm | xargs -I stat stat x | awk '{print}'` or `echo rm | xargs -I{} {} x | awk '{print}'`
- **THEN** the command is blocked

#### Scenario: The listing is run as code
- **WHEN** the command is `find . -name '*.sh' | xargs cat | sh`
- **THEN** the command is blocked
