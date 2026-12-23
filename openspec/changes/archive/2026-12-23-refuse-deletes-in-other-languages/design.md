## Context

Python in files and heredocs is parsed, but names are compared as written, so an import under another name
hides a call. Inline code is matched against a short text pattern. Node has only the text pattern.

## Goals / Non-Goals

Goals: refuse the ordinary spellings; refuse everything refused today, except Python that only names a
delete.

Non-goals: names a program builds at run time; script files run any way but the ones already read; Ruby,
Perl, R and Julia script files; `tsx -e`.

## Decisions

### D1. The new checks are added to the old ones

Each place keeps its text or parse check and is also refused when the new one finds a delete, so a mistake
in the new code cannot allow what was refused. The one place that loosens is D5.

### D2. Python names

One pass collects what each name may stand for: imports, star imports of the known functions, and
assignments of a name, an attribute or `__import__('os')`. Scope is ignored, so a name used for two things
counts as both. A module reached through another (`pathlib.os`) is matched on the last two parts. A delete
function that is only mentioned as a value (`map(os.remove, xs)`) is a delete with an unknown target.
Aliases are kept only for the modules that matter, so the work stays linear in the length of the script.

Code that builds code at run time is also searched as text, less the deletes already approved.

### D3. Allowances in inline code

A target is literal when it is a string, `Path(...)`, a `/` or `os.path.join` of literals, or a name bound
exactly once in the whole text to one of those; a parameter or loop variable of the same name makes it
unknown. The link, move and program search also reads the resolved names of the calls, so
`from os import symlink as s` turns the allowance off. `os.removedirs` has no allowance because it goes on
to remove parents. Files and heredocs keep having no scratchpad allowance.

### D4. Node, Bun and Deno

There is no parser, so methods are matched by name on any receiver, and plain names when a destructuring or
import brings them in. A string that names one is refused. The scratchpad allowance needs a complete
literal first argument. `cp` turns it off as well as links and moves, because a copied tree can hold links.
Script files are matched on the call only, on an `fs`-like receiver, so comments and other `.rm(` methods
do not count.

### D5. Python that only names a delete

Allowed only when the matches are all inside strings and comments; the code imports nothing outside a short
list of modules that run no text, uses no `exec`-like, private or double-underscore name and writes no file;
and the line is one such command beside plain readers, with no file written and no other program.
`python3 -i` is excluded because it reads a program from stdin afterwards. Anything else keeps the refusal.

### D6. Other languages

`ruby` and `perl` were already opaque; only the names were missing. They are searched only beside those
programs, because `file.remove` is an ordinary method elsewhere. `Rscript`, `R` and `julia` are opaque only
when given code, so `Rscript plot.R; rm <scratchpad>/a` stays allowed.

## Risks

Inline cleanup of a computed path (`for p in Path('build').glob('*.o'): p.unlink()`) is newly refused, as it
already was in heredocs. A Node build script that clears its output folder is newly refused when run as
`node build.js`, as `bash build.sh` already is. Neither occurs in the replayed history; see tasks.
