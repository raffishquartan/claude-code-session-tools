# hooks/bash-hard-deny-inline-deletes Specification

## Purpose
Defines which deletes written in Python, JavaScript, Ruby, Perl, R and Julia the `bash-hard-deny` PreToolUse hook refuses, which inline ones it allows, and how long the analysis may take.

## Requirements

### Requirement: Python deletes are found under any imported or assigned name
The hook SHALL refuse Python code that calls, renames or passes on `os.remove`, `os.unlink`, `os.rmdir`,
`os.removedirs` or `shutil.rmtree`, or calls `unlink` or `rmdir` on any object, and Python code that shells
out with a literal command starting with a delete verb. A function SHALL count under every name that an
import (with or without `as`, or `*`), a plain assignment, `__import__('<module>')` or
`importlib.import_module('<module>')` may give it, and when reached through another module
(`pathlib.os.remove`). This SHALL hold for inline code (rule `inline-delete`), heredocs (rule `heredoc`),
and code in a script file, piped in or written in the line (rule `script-file`). Code that does not parse,
or that builds code at run time, SHALL also be searched as text. Every refusal the hook made before by text
or by parse SHALL stand.

#### Scenario: Path methods and directory calls
- **WHEN** the command is `python3 -c "from pathlib import Path; Path('/home/alice/x').unlink()"` or `python3 -c "import os; os.rmdir('/home/alice/x')"`
- **THEN** the command is blocked with rule `inline-delete`

#### Scenario: Imported and renamed functions
- **WHEN** the code is `from os import remove as r; r('/home/alice/x')`, `import shutil as s; s.rmtree('/home/alice/x')` or `from subprocess import run; run(['rm', '/home/alice/x'])`, given with `-c`, in a heredoc or in a script file
- **THEN** the command is blocked

#### Scenario: Function passed on without a call
- **WHEN** the command is `python3 -c "from shutil import rmtree; list(map(rmtree, xs))"`
- **THEN** the command is blocked

#### Scenario: Other methods of the same name
- **WHEN** the command is `python3 -c "xs = [1, 2]; xs.remove(1)"`
- **THEN** the command is allowed

### Requirement: Allowances cover the new spellings in inline code
Inline Python SHALL be allowed to delete an absolute literal path that passes the scratchpad check, and a
variable every assignment of which in the same code is a temp file or folder the code makes
(`tempfile.mkstemp`, `mkdtemp`, `NamedTemporaryFile`, `TemporaryDirectory`, also as `with ... as d`) or a
literal path below one, in every spelling above except `os.removedirs`, which removes parents. A path SHALL count as literal when it is a
string, `Path(...)`, or a `/` or `os.path.join` of literals, or a name bound exactly once in the code, to one
of those. Inline Node, Bun and Deno code SHALL be allowed to delete an absolute literal first argument that
passes the scratchpad check. The scratchpad allowance SHALL NOT apply when the code links, renames, moves,
changes directory or runs a program under any imported name, or when Node code copies files. Script files and
heredocs SHALL have no scratchpad allowance.

#### Scenario: Literal scratchpad path
- **WHEN** the command is `python3 -c "from pathlib import Path; Path('<scratchpad>/a').unlink()"` or `node -e "require('fs').rmSync('<scratchpad>/a')"`
- **THEN** the command is allowed

#### Scenario: Own temp folder
- **WHEN** the command is `python3 -c "import os, tempfile; d = tempfile.mkdtemp(); os.rmdir(d)"`, or the code makes `d = Path(tempfile.mkdtemp())` and calls `(d / 'a').unlink()`
- **THEN** the command is allowed

#### Scenario: Not only a temp folder
- **WHEN** the inline code also assigns that name another path, or joins `..`, an absolute path or a computed part to it
- **THEN** the command is blocked

#### Scenario: Link made under another name
- **WHEN** the inline code is `from os import symlink as s, rmdir; s('/home/alice', '<scratchpad>/a'); rmdir('<scratchpad>/a/x')`
- **THEN** the command is blocked

#### Scenario: Name bound twice
- **WHEN** the inline code assigns `p` a scratchpad path and then another path, and calls `p.unlink()`
- **THEN** the command is blocked

### Requirement: JavaScript deletes are found by method name
Inline `node -e` or `-p`, `bun -e` or `-p` and `deno eval` code SHALL be refused with rule `inline-delete` when
it names `rmSync`, `unlinkSync` or `rmdirSync`, calls a member `rm`, `unlink` or `rmdir` of any object or
passes on one of `fs`, reads one of these by name in brackets, calls one of those
after importing it by name or passes it on, renames one while importing it, names `Deno.remove` or `Deno.removeSync`, calls
`delete` on `Bun.file(...)`, or runs a literal delete command through `child_process`, `Bun.spawn`, `Bun.$` or
`Deno.Command`. A name inside a string or comment SHALL NOT count, unless the code can run or write text or
the hook cannot tell where the string ends (after a regular expression, a division or a template that holds
code); `fs.unlinkSync` and `fs.rmdirSync` SHALL count anywhere in inline code. A script file or heredoc run by `node` SHALL be refused
when it names one of the `Sync` functions outside an import, calls `rm`, `unlink` or `rmdir` on `fs`, `fsp`, `fsPromises`,
`promises` or `require(...)`, uses one imported by name from `fs`, or calls `Deno.remove`.

#### Scenario: Node spellings
- **WHEN** the inline code is `require('fs').rmSync('/home/alice/x')`, `fs.promises.rm('/home/alice/x')` or `const {rm} = require('fs/promises'); rm('/home/alice/x')`
- **THEN** the command is blocked with rule `inline-delete`

#### Scenario: Node script file
- **WHEN** the command is `node x.mjs` and the file calls `fs.rmSync`
- **THEN** the command is blocked with rule `script-file`

#### Scenario: Unrelated names
- **WHEN** the command is `node -e "const o = {rm: 1}; console.log(o)"`, `node -e "console.log('call rmSync by hand')"` or `node -e 'console.log(require("./package.json").scripts.rm)'`
- **THEN** the command is allowed

### Requirement: Ruby, Perl, R and Julia deletes are refused
When a line runs `ruby` or `perl`, the delete calls of those languages (`File.delete`, `Dir.delete`,
`Pathname(...).delete`, `FileUtils.rm_rf`, `rmtree`, `remove_tree` and similar) SHALL count as delete
mentions, and SHALL NOT count in other lines. Inline code of `Rscript`, `R` or `julia` SHALL be refused with
rule `inline-delete` when it calls a file delete (`file.remove`, `unlink`, `dir_delete`, `rm` in Julia) or
runs a literal delete command. `rm()` in R removes variables and SHALL NOT count.

#### Scenario: Inline deletes
- **WHEN** the command is `ruby -e "File.delete('/home/alice/x')"`, `Rscript -e "file.remove('/home/alice/x')"` or `julia -e "rm('/home/alice/x')"`
- **THEN** the command is blocked, with rule `delete-opaque` for Ruby and `inline-delete` for R and Julia

#### Scenario: Script file beside a scratchpad delete
- **WHEN** the command is `Rscript plot.R; rm <scratchpad>/a` or `Rscript -e 'rm(list=ls())'`
- **THEN** the command is allowed

#### Scenario: Same words elsewhere
- **WHEN** the command is `source .venv/bin/activate && grep -rn file.remove src`
- **THEN** the command is allowed

### Requirement: Text that names a delete in inline Python stays refused
Inline Python that names `os.remove`, `os.unlink`, `shutil.rmtree` or another delete the text search knows
SHALL be refused also when the name is only in a string or comment.

#### Scenario: Printing a name
- **WHEN** the command is `python3 -c "print('os.remove')"`
- **THEN** the command is blocked

### Requirement: The analysis ends before the hook times out
The hook SHALL refuse a command with rule `analysis-error` when its analysis is not finished after 1.5
seconds, whatever it is doing, because a hook that times out lets the command run. The hook's process SHALL
end as soon as a refusal is printed and logged. The time the
merged-branch check waits for the network SHALL NOT count. The hook SHALL also refuse with that rule a script
file over 10 MB, and Python code over 200,000 characters, or over 300,000 in one command, or whose f-strings make
the number of `{` times the length exceed 2,000,000,000 in one command, except a script file that names no function a
delete needs or that holds a NUL byte, which is searched as text.

#### Scenario: Padded code
- **WHEN** the command is `node -e '{a'` with 80,000 blanks inside the quotes, or inline Python with thousands of chained aliases, followed by `; sudo ls`
- **THEN** the command is blocked, well inside the hook's timeout

#### Scenario: Analysis that does not end
- **WHEN** the analysis of a command is still running after 1.5 seconds
- **THEN** the command is blocked with rule `analysis-error`
