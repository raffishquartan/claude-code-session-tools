## Context

Python in files and heredocs is parsed, but names are compared as written, so an import under another name
hides a call. Inline code is matched against a short text pattern. Node has only the text pattern.

## Goals / Non-Goals

Goals: refuse the ordinary spellings; refuse everything refused today; finish inside the hook's timeout.

Non-goals: names a program builds at run time; script files run any way but the ones already read; Ruby,
Perl, R and Julia script files; `tsx -e`.

## Decisions

### D1. The new checks are added to the old ones

Each place keeps its text or parse check and is also refused when the new one finds a delete, so a mistake
in the new code cannot allow what was refused. Nothing loosens.

### D2. Python names

One pass collects what each name may stand for: imports, star imports of the known functions, and
assignments of a name, an attribute or `__import__('os')`. Scope is ignored, so a name used for two things
counts as both. A module reached through another (`pathlib.os`) is matched on the last two parts. A delete
function that is only mentioned as a value (`map(os.remove, xs)`) is a delete with an unknown target.
What a name stands for is kept only as an entry of the fixed list of known functions and modules, so the
sets cannot grow with the script and the work stays linear. Each text is parsed once and the result shared.

Code that builds code at run time is also searched as text, less the deletes already approved.

### D3. Allowances in inline code

A target is literal when it is a string, `Path(...)`, a `/` or `os.path.join` of literals, or a name bound
exactly once in the whole text to one of those; a parameter or loop variable of the same name makes it
unknown. The link, move and program search also reads the resolved names of the calls, so
`from os import symlink as s` turns the allowance off. `os.removedirs` has no allowance because it goes on
to remove parents. Files and heredocs keep having no scratchpad allowance.

### D4. Node, Bun and Deno

There is no parser, so methods are matched by name on any receiver, and plain names when a destructuring or
import brings them in. A name inside a string or comment does not count, but only while a simple scan can
follow the text: it gives up at the first regular expression, division or template with code, and when the
code can run or write text, and then every name counts. The scratchpad allowance needs a complete
literal first argument. `cp` turns it off as well as links and moves, because a copied tree can hold links.
Script files are matched on the call only, on an `fs`-like receiver, so other `.rm(` methods do not count.

### D5. Time

The hook is killed after 5 seconds and the command then runs, so slow analysis is a way through. Budgets
count known loops, but not a slow regular expression or a loop nobody thought of. `main()` therefore sets an
interval timer that raises the budget error after 1.5 seconds, wherever the analysis is; it repeats and is
remembered, because Python drops an exception raised inside a destructor. The parser cannot be interrupted,
so Python over 200,000 characters, or 300,000 in one command, is refused before parsing. In a text with
f-strings each `{` costs the parser a pass over the text, so the number of `{` times the length has a limit of
its own (at most about 0.2 s of parsing on Python 3.11, the slowest); ordinary long scripts stay far below it. After a refusal is printed
and logged the process ends at once, because freeing the parsed code can take seconds and the harness waits for
the exit. A script file past that limit that names no
function a delete needs (a large data file, for example) is searched as text instead. The merged-branch check
pauses the timer: it has time limits of its own.

An exemption for inline Python that only prints a delete name was tried and dropped. Text can reach an
interpreter in more ways than a list can hold.

### D6. Other languages

`ruby` and `perl` were already opaque; only the names were missing. They are searched only beside those
programs, because `file.remove` is an ordinary method elsewhere. R and Julia code is searched directly for its
own delete calls: making the runners opaque would refuse `rm(list=ls())`, which removes variables, and
`Rscript -e '...' && rm <scratchpad>/a`.

## Risks

Inline cleanup of a computed path (`for p in Path('build').glob('*.o'): p.unlink()`) is newly refused, as it
already was in heredocs. A Node build script that clears its output folder is newly refused when run as
`node build.js`, as `bash build.sh` already is. Neither occurs in the replayed history; see tasks.
Inline Python that calls `unlink` on a shared memory block is allowed only when the code creates the block
under a plain name. A system without interval timers (Windows) has the size limits only.
