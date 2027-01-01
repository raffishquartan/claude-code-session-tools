# hooks/bash-hard-deny-readable-shapes Specification

## Purpose
Defines the exact command shapes that `bash-hard-deny` reads in full although they contain a
construct that is otherwise opaque: a command word held in a variable assigned at the start of the
line, a read-only `awk` program, and an out-of-process runner in a line of read-only commands. Each
shape is a whitelist. A command that does not match a shape exactly is treated as it was before.

## Requirements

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

### Requirement: No shape applies to a line the parser may misread
No shape SHALL apply to a line whose text holds a backslash followed by a newline (the shell
removes it before reading `$` and quotes, so `$\<newline>'...'` is ANSI-C text the parser does
not decode), a carriage return, or another control character other than tab and newline. An
unquoted `(`, such as a zsh glob qualifier, puts a command in a subshell, which every shape refuses.

#### Scenario: Line continuation after a dollar sign
- **WHEN** the command is `awk $` followed by a backslash-newline and `'BEGIN{\x73ystem("rm -rf /home/alice/x")}'`
- **THEN** the command is blocked

#### Scenario: zsh glob qualifier next to awk
- **WHEN** the command is `awk '{print}' /(e:'rm -rf /home/alice/x':)`
- **THEN** the command is blocked

### Requirement: A read-only awk is not opaque only in a read-only line
A read-only `awk` SHALL be treated as not opaque only when every command of the line is a read-only
companion or a whitelisted runner, under the rules for a runner's line (no file redirect, no stdin
feed, no assignment, no subshell, literal words). Its output can then reach nothing that runs code
or writes a file. Elsewhere, including after `find -exec`, it stays opaque.

#### Scenario: awk output fed to code
- **WHEN** the command is `awk 'BEGIN{print "rm -rf /home/alice/x"}' | xargs -0 sh -c`, `awk 'BEGIN{print "x"}' | python3 -; echo rm` or `awk 'BEGIN{print "rm -rf /home/alice/x"}' > /tmp/s1/a.sh; bash /tmp/s1/a.sh`
- **THEN** the command is blocked

### Requirement: The variable shape needs a line with no delete text and no privilege command
The variable shape SHALL NOT apply when the line, raw or quote-decoded, mentions a delete anywhere
(arguments included), when the value names `sudo` or `doas` as a word, or when a command after a
pipe is not a read-only companion.

#### Scenario: Privilege command behind an unknown wrapper
- **WHEN** the command is `CMD="uv run sudo ls"; $CMD`
- **THEN** the command is blocked

#### Scenario: Delete text in the use site's arguments
- **WHEN** the command is `CMD=git; $CMD -c alias.st='!rm -rf ~' st`
- **THEN** the command is blocked

#### Scenario: Output of the variable's command fed to code
- **WHEN** the command is `CMD="ccst pdata list"; $CMD | python3`
- **THEN** the command is blocked

### Requirement: A command word held in a leading literal variable is checked as written out
When a line meets the two requirements below, the hook SHALL check each unquoted `$NAME` or
`${NAME}` command word as if the value were written in its place, in two versions checked by every
rule: value split into words, and value as one word. Both SHALL contain nothing opaque and both
SHALL be allowed. A refusal SHALL name the rule that refused. Otherwise the variable is treated as
before. On zsh, which does not split an unquoted `$NAME`, the allowed line runs nothing useful.

#### Scenario: Loop over a command held in a variable
- **WHEN** the command is `CMD="ccst pdata add --project project-alpha --group notes --title x"; for i in 1 2 3; do $CMD; done; ccst pdata list --project project-alpha --limit 5`
- **THEN** the command is allowed, and on zsh it fails at run time with "command not found"

#### Scenario: The value is a delete
- **WHEN** the command is `CMD="rm -rf build"; $CMD`
- **THEN** the command is blocked

#### Scenario: The rewritten line goes through every rule
- **WHEN** the command is `CMD="git push origin :old"; $CMD`
- **THEN** the command is blocked by rule `git-push-delete`

#### Scenario: sudo held in a variable
- **WHEN** the command is `CMD=sudo; $CMD whoami` or `CMD="sudo ls"; for i in 1; do $CMD; done`
- **THEN** the command is blocked by rule `delete-outside-allowed` with trigger `dynamic-command-word`

### Requirement: The variable's assignment and value are fixed
The line's first simple command SHALL hold only assignment words and end with `;`, `&&` or a
newline. `NAME` SHALL match `^[A-Za-z][A-Za-z0-9_]*$`, be written unquoted, be assigned once, and
not be a variable bash or zsh sets itself. The value SHALL be literal, use only letters, digits,
spaces and `_ . : / , % @ + -` (no `=`), and not mention a delete. The value's first word SHALL NOT
be a shell builtin other than `echo`, `true`, `false` or `pwd`.

#### Scenario: A shell-managed name
- **WHEN** the command is `_=ls; echo rm; $_ -rf x` or `REPLY=ls; read; $REPLY -rf x`
- **THEN** the command is blocked

#### Scenario: A quoted name is not an assignment
- **WHEN** the command is `"CMD"=ls; $CMD -rf x`
- **THEN** the command is blocked

#### Scenario: Shell syntax in the value
- **WHEN** the command is `CMD="ls;rm x"; $CMD`, `CMD='l*'; $CMD; echo rm` or `CMD=A=./x; $CMD; echo rm`
- **THEN** the command is blocked

### Requirement: Nothing else in the line can change the variable
Other words SHALL be literal and SHALL NOT contain `NAME` as a whole token after quote removal. No
assignment or `for` loop SHALL set a shell-managed variable such as `IFS`. Other commands SHALL be a
`for` loop over another variable, a keyword, `echo`, `true`, `false`, `pwd`, or a non-builtin
program. The line SHALL have no later assignment-only command, subshell, substitution, arithmetic,
function definition, heredoc or here-string.

#### Scenario: IFS splits the value into a delete
- **WHEN** the command is `CMD=rm_-rf_/home/alice/project; IFS=_; $CMD`, `CMD=unlinkXnotes.txt; IFS=X; $CMD` or `CMD=rm_x; for IFS in _; do $CMD; done`
- **THEN** the command is blocked

#### Scenario: The variable is set again by a quoting trick
- **WHEN** the command is `CMD=ls; printf -v "C""MD" rm; $CMD -rf x`, `CMD=ls; read C''MD <<< rm; $CMD -rf x`, `CMD=ls; export C\MD=rm; $CMD -rf x` or `CMD=ls; eval "C""MD=rm"; $CMD -rf x`
- **THEN** the command is blocked

#### Scenario: A builtin that runs code in the shell
- **WHEN** the command is `CMD=ls; source ./env.sh; $CMD; echo rm`
- **THEN** the command is blocked

### Requirement: Forms the variable rule does not resolve
The hook SHALL NOT resolve an array, a quoted `"$NAME"`, a use site with a dynamic argument, or a
variable assigned anywhere but the line's first command. Functions and aliases from the user's
shell snapshot SHALL be trusted as they are for any literal command name.

#### Scenario: Quoted use
- **WHEN** the command is `CMD=ls; "$CMD"; echo rm`
- **THEN** the command is blocked

### Requirement: A read-only awk program is not opaque
The hook SHALL NOT treat `awk`, `gawk`, `mawk` or `nawk` as opaque when its only options are
`-F <sep>` or `-F<sep>` (separator not starting with `-`), `-v <name>=<value>` or
`-v<name>=<value>`, and `--`. Its program SHALL be one literal word that does not start with `-` and
contains none of `system`, `getline`, `|`, `>`, `@` or a backslash-newline. Every later word SHALL
be literal and not start with `-`, except a lone `-`. It SHALL NOT be run by `xargs`.

#### Scenario: awk printing a field next to a grep for a delete word
- **WHEN** the command is `awk '{print $1}' notes.txt | grep -c unlink`
- **THEN** the command is allowed

#### Scenario: awk after a grep for a delete call
- **WHEN** the command is `grep -n "os.remove" src/foo.py | awk -F: '{print $1}'`
- **THEN** the command is allowed

#### Scenario: awk running code
- **WHEN** the command is `awk 'BEGIN{system("rm x")}'`, `awk '{print | "sh"}' f; echo rm`, `awk 'BEGIN{"rm x" | getline}'`, `awk '{print > "s.sh"}' f; echo rm`, `awk 'BEGIN{sys'"tem"'("rm x")}'` or `gawk '@load "filefuncs"; BEGIN{unlink("x")}'`
- **THEN** the command is blocked

### Requirement: Other awk options keep awk opaque
Any awk option outside the whitelist, including `-f`, `--file`, any long option or abbreviation,
`-W`, `-e`, `-i`, `-l` and `-E`, SHALL leave awk opaque as before. A program comparing with `>` or
using `||` is also opaque, an accepted over-refusal.

#### Scenario: awk options outside the whitelist
- **WHEN** the command is `awk -f prog.awk notes.txt; echo rm`, `awk -fprog.awk f; echo rm`, `gawk --file=prog.awk f; echo rm`, `gawk --fi=prog.awk f; echo rm`, `mawk -W exec prog.awk; echo rm`, `gawk -e 'BEGIN{}' f; echo rm`, `gawk -l filefuncs '{print}' f; echo rm` or `awk -F -f prog.awk f; echo rm`
- **THEN** the command is blocked

### Requirement: A whitelisted runner in a read-only line is searched only in its own words
When a line runs `ssh`, `make` or `gmake` in a whitelisted form and meets the two requirements
below, the hook SHALL search only each runner's own words for a delete mention. `ssh` allows flags
from `46aCknqTtvxy`, `-p`/`-l`/`-i` with a value, a host, and a remote command of read-only
companions without `^` or `%`, with no word after the host starting with `-`. `make`/`gmake` allow
`-k -s -n -B -i --no-print-directory -j[N] -C <dir>` and plain targets.

#### Scenario: make followed by a git log search for a delete word
- **WHEN** the command is `make test && git log --oneline | grep -i "rm "`
- **THEN** the command is allowed

#### Scenario: ssh followed by a reminder that names a delete
- **WHEN** the command is `ssh host-alpha 'ls /var/log'; echo "remember to rm the cache later"`
- **THEN** the command is allowed

#### Scenario: The runner's own words mention a delete
- **WHEN** the command is `ssh host-alpha 'rm -rf x'`
- **THEN** the command is blocked

#### Scenario: ssh options or remote commands that run code
- **WHEN** the command is `ssh -o ProxyCommand='sh -c x' host-alpha ls; echo rm`, `ssh -F ./cfg host-alpha ls; echo rm`, `ssh host-alpha -oProxyCommand=x ls; echo rm` or `ssh host-alpha 'ps ax -o args | grep "r[m] -rf" | sh'; echo "rm -rf ~"`
- **THEN** the command is blocked

### Requirement: The runner's line cannot feed it
The line SHALL have no subshell, substitution, arithmetic, function definition, heredoc,
here-string, stdin redirection, prefix assignment, assignment-only command or non-literal word, and
nothing opaque except the runners. Output redirections SHALL be only to `/dev/null` or copies of a
descriptor. No runner SHALL come after any pipe in the line, even one into `{ }`, `if`, a loop
or `case`. Code a runner reads from disk or a remote host is no worse than the runner alone.

#### Scenario: A pipe into a compound command
- **WHEN** the command is `echo TEXT | { true; make shell; }; echo rm`, `echo TEXT | if true; then make shell; fi; echo rm` or `{ true; make shell; } <<< 'rm x'`
- **THEN** the command is blocked

#### Scenario: An assignment in the runner's line
- **WHEN** the command is `MAKEFLAGS=-k; make test; echo rm`
- **THEN** the command is blocked

#### Scenario: A file written for the runner in the same line
- **WHEN** the command is `echo 'x: ; rm -rf ~' > Makefile; make x` or `git log -1 --format='x: ; rm -rf ~' --output=Makefile; make x`
- **THEN** the command is blocked

#### Scenario: Text fed to the runner
- **WHEN** the command is `echo "rm -rf ~" | make -f -`, `make -f /dev/stdin <<< 'x: ; rm -rf ~'`, `RM='rm -rf ~' make clean` or `export RM='rm -rf ~'; make clean`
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

### Requirement: A file's name is not a delete mention next to a heredoc
In a line that is opaque only because it shows a heredoc, or writes one to a `.md` or `.txt` file, and runs code, the hook SHALL NOT count a delete verb that begins the name of a file with a
common text or script ending, nor `-delete` inside a word. A verb followed by a separate file name, `-delete` and `--delete` as options, and
delete calls in code SHALL count. Every other opaque line SHALL be searched as before.

#### Scenario: script named after a delete
- **WHEN** a heredoc that names `hooks/calendar-delete-list.sh` is written and the line then runs `bash check.sh`
- **THEN** the command is not refused

#### Scenario: another kind of opaque line
- **WHEN** a line that loops over scripts with `./$h` also holds `rm-old.md`
- **THEN** the command is refused

### Requirement: xargs with a program that prints is not a delete mention next to a heredoc
In such a line the hook SHALL NOT count `xargs` when its program is `basename`, `dirname`, `wc`, `stat`, `file`, `readlink` or `realpath`, without a
path, after only the options `-0`, `-r`, `-t`, `-n`, `-P` and `-L`.

#### Scenario: names in a loop
- **WHEN** a line writes a heredoc and loops over `$(ls -d skills/*/ | xargs -n1 basename)` to run a script
- **THEN** the command is not refused

### Requirement: A document written from a heredoc is not code
`cat > NAME.md <<E` with nothing piped SHALL NOT make a line that also runs code opaque, when no other command holds the name, `.md`, a pattern
or an expansion (commands that only print excepted), the line makes no link and changes no folder, and NAME.md is not already a link.

#### Scenario: notes and a script
- **WHEN** a line writes `notes.md` from a heredoc that names a delete, then runs `bash check.sh`
- **THEN** the command is not refused

#### Scenario: the document is named again
- **WHEN** the line then runs `bash notes.md`, `bash check.sh notes.md` or `bash *.md`
- **THEN** the command is refused

### Requirement: A loop over the scripts of a folder is read script by script
When the line is one loop over names or patterns with a script ending and runs `./$NAME`, the hook SHALL look up the matching files in the current
folder and check each like a script named in full. It SHALL refuse the line as before when a name matches nothing or holds a
folder, or when the loop holds a command other than `echo`, `printf`, tests and the script.

#### Scenario: harmless scripts
- **WHEN** the line is `for h in *.sh; do printf x | ./$h; done` and no script deletes
- **THEN** the command is not refused

#### Scenario: a script that the loop writes
- **WHEN** the line is `for h in check.sh; do cp /tmp/a $h; ./$h; done`
- **THEN** the command is refused

#### Scenario: a script that deletes
- **WHEN** one of the matching scripts holds `rm -rf project-alpha`
- **THEN** the command is refused
