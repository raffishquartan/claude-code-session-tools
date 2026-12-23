# hooks/bash-hard-deny-inline-deletes Specification

## Purpose
Defines which deletes written in Python, JavaScript, Ruby, Perl, R and Julia the `bash-hard-deny` PreToolUse hook refuses, which inline ones it allows, and when inline Python that only names a delete passes.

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
or by parse SHALL stand, except as stated under "Inline Python that only names a delete is allowed".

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
variable assigned in the same code from `tempfile.mkstemp`, `mkdtemp` or `NamedTemporaryFile`, in every
spelling above except `os.removedirs`, which removes parents. A path SHALL count as literal when it is a
string, `Path(...)`, or a `/` or `os.path.join` of literals, or a name bound exactly once in the code, to one
of those. Inline Node, Bun and Deno code SHALL be allowed to delete an absolute literal first argument that
passes the scratchpad check. The scratchpad allowance SHALL NOT apply when the code links, renames, moves,
changes directory or runs a program under any imported name, or when Node code copies files. Script files and
heredocs SHALL have no scratchpad allowance.

#### Scenario: Literal scratchpad path
- **WHEN** the command is `python3 -c "from pathlib import Path; Path('<scratchpad>/a').unlink()"` or `node -e "require('fs').rmSync('<scratchpad>/a')"`
- **THEN** the command is allowed

#### Scenario: Own temp folder
- **WHEN** the command is `python3 -c "import os, tempfile; d = tempfile.mkdtemp(); os.rmdir(d)"`
- **THEN** the command is allowed

#### Scenario: Link made under another name
- **WHEN** the inline code is `from os import symlink as s, rmdir; s('/home/alice', '<scratchpad>/a'); rmdir('<scratchpad>/a/x')`
- **THEN** the command is blocked

#### Scenario: Name bound twice
- **WHEN** the inline code assigns `p` a scratchpad path and then another path, and calls `p.unlink()`
- **THEN** the command is blocked

### Requirement: JavaScript deletes are found by method name
Inline `node -e` or `-p`, `bun -e` or `-p` and `deno eval` code SHALL be refused with rule `inline-delete` when
it names `rmSync`, `unlinkSync` or `rmdirSync`, uses a member `rm`, `unlink` or `rmdir`, calls one of those
after importing it by name, renames one while importing it, names `Deno.remove` or `Deno.removeSync`, calls
`delete` on `Bun.file(...)`, or runs a literal delete command through `child_process`, `Bun.spawn`, `Bun.$` or
`Deno.Command`. A string that names one SHALL count. A script file or heredoc run by `node` SHALL be refused
when it calls one of the `Sync` functions, `rm`, `unlink` or `rmdir` on `fs`, `fsp`, `fsPromises`,
`promises` or `require(...)`, or `Deno.remove`.

#### Scenario: Node spellings
- **WHEN** the inline code is `require('fs').rmSync('/home/alice/x')`, `fs.promises.rm('/home/alice/x')` or `const {rm} = require('fs/promises'); rm('/home/alice/x')`
- **THEN** the command is blocked with rule `inline-delete`

#### Scenario: Node script file
- **WHEN** the command is `node x.mjs` and the file calls `fs.rmSync`
- **THEN** the command is blocked with rule `script-file`

#### Scenario: Unrelated names
- **WHEN** the command is `node -e "const o = {rm: 1}; console.log(o)"`
- **THEN** the command is allowed

### Requirement: Ruby, Perl, R and Julia delete names are delete mentions
When a line runs `ruby`, `perl`, or `Rscript`, `R` or `julia` with inline code, the delete calls of those
languages (`File.delete`, `Dir.delete`, `FileUtils.rm_rf`, `rmtree`, `remove_tree`, `file.remove`, `dir_delete`
and similar) SHALL count as delete mentions. `Rscript`, `R` and `julia` SHALL be opaque runners when given
inline code, and not otherwise. The names SHALL NOT count in other lines.

#### Scenario: Inline deletes
- **WHEN** the command is `ruby -e "File.delete('/home/alice/x')"`, `Rscript -e "file.remove('/home/alice/x')"` or `julia -e "rm('/home/alice/x')"`
- **THEN** the command is blocked with rule `delete-opaque`

#### Scenario: Script file beside a scratchpad delete
- **WHEN** the command is `Rscript plot.R; rm <scratchpad>/a`
- **THEN** the command is allowed

#### Scenario: Same words elsewhere
- **WHEN** the command is `source .venv/bin/activate && grep -rn file.remove src`
- **THEN** the command is allowed

### Requirement: Inline Python that only names a delete is allowed
Inline `python -c` code whose only delete names are inside strings and comments SHALL be allowed when all of
these hold: it parses; it imports only modules on a short list that neither run text nor write files; it uses
no name that runs text, no private or double-underscore name and no other module reached as an attribute; it
writes no file and runs no program; `-c` follows only flags that do not start an interactive session; the line
is not opaque, writes no file, runs no other code, and otherwise holds only plain readers such as `head` or
`grep`. In every other case the refusal SHALL stand.

#### Scenario: Printing a name
- **WHEN** the command is `python3 -c "print('os.remove')"`
- **THEN** the command is allowed

#### Scenario: Text that may run
- **WHEN** the command is `python3 -c "exec('import os; os.remove(p)')"`, `python3 -c "print('import os; os.remove(p)')" > x.py` or `python3 -c "print('os.remove')"; ./x.sh`
- **THEN** the command is blocked

#### Scenario: Node has no parser
- **WHEN** the command is `node -e "console.log('fs.unlinkSync')"`
- **THEN** the command is blocked
