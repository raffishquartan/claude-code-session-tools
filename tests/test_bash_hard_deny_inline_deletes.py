"""bash-hard-deny: deletes written in Python, Node, Ruby, Perl, R and Julia (change
refuse-deletes-in-other-languages). Every string is only analysed, never run."""
from __future__ import annotations

import io
import json
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import HookContext, check_command_detailed
from hooks.hard_deny_languages import MAX_PYTHON_CHARS

_CTX = HookContext(cwd="/home/alice/project-alpha")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: "stubbed")


@pytest.fixture
def pad(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> HookContext:
    """A session whose scratchpad exists and whose cwd is outside it."""
    monkeypatch.setenv("CLAUDE_CODE_TMPDIR", str(tmp_path / "tmproot"))
    scratchpad = (tmp_path / "scratchpad").resolve()
    scratchpad.mkdir()
    return HookContext(scratchpad=scratchpad, cwd="/home/alice/project-alpha")


def _rule(command: str, ctx: HookContext = _CTX) -> str | None:
    denial = check_command_detailed(command, ctx)
    return None if denial is None else denial.rule


# ---- Python ----

_PYTHON_DELETES = [
    "from pathlib import Path; Path('/home/alice/x').unlink()",
    "from pathlib import Path; Path('/home/alice/x').rmdir()",
    "import pathlib; pathlib.Path('/home/alice/x').unlink(missing_ok=True)",
    "from pathlib import Path; [p.unlink() for p in Path('.').glob('*.log')]",
    "from pathlib import Path; list(map(Path.unlink, Path('.').iterdir()))",
    "import os; os.rmdir('/home/alice/x')",
    "import os; os.removedirs('/home/alice/x')",
    "from os import remove; remove('/home/alice/x')",
    "from os import remove as r; r('/home/alice/x')",
    "from os import *; remove('/home/alice/x')",
    "import os as o; o.remove('/home/alice/x')",
    "import os; o = os; o.remove('/home/alice/x')",
    "import os; f = os.rmdir; f('/home/alice/x')",
    "from shutil import rmtree; rmtree('/home/alice/x')",
    "import shutil as s; s.rmtree('/home/alice/x')",
    "from shutil import rmtree; list(map(rmtree, ['/home/alice/x']))",
    "from pathlib import os; os.rmdir('/home/alice/x')",
    "__import__('os').rmdir('/home/alice/x')",
    "import importlib; importlib.import_module('shutil').rmtree('/home/alice/x')",
    "from subprocess import run; run(['rm', '-rf', '/home/alice/x'])",
    "import subprocess as sp; sp.run(['rm', '-rf', '/home/alice/x'])",
    "from os import system; system('rm -rf /home/alice/x')",
    "import subprocess; r = subprocess.run; r(['rm', '/home/alice/x'])",
    # Dynamic code elsewhere does not hide a delete that is in plain sight.
    "from os import remove; getattr(remove, 'x', 0); remove('/home/alice/x')",
    "import sys; getattr(sys, 'path'); import subprocess as s; s.run(['rm', '/home/alice/x'])",
]


@pytest.mark.parametrize("code", _PYTHON_DELETES)
def test_inline_python_delete_is_refused(code: str) -> None:
    assert _rule(f'python3 -c "{code}"') == "inline-delete"


@pytest.mark.parametrize("code", _PYTHON_DELETES)
def test_python_heredoc_delete_is_refused(code: str) -> None:
    body = code.replace("; ", "\n")
    assert _rule(f"python3 - <<'EOF'\n{body}\nEOF") == "heredoc"


@pytest.mark.parametrize("code", _PYTHON_DELETES)
def test_python_script_file_delete_is_refused(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.py"
    script.write_text(code.replace("; ", "\n") + "\n", encoding="utf-8")
    assert _rule(f"python3 {script}") == "script-file"


@pytest.mark.parametrize("code", _PYTHON_DELETES)
def test_python_file_written_then_run_is_refused(code: str) -> None:
    body = code.replace("; ", "\n")
    assert _rule(f"cat > x.py <<'EOF'\n{body}\nEOF\npython3 x.py") is not None


@pytest.mark.parametrize("command", [
    "uv run python -c \"import os; os.rmdir('/home/alice/x')\"",
    ".venv/bin/python -c \"from os import remove; remove('/home/alice/x')\"",
    "bash -c \"python3 -c 'from shutil import rmtree; rmtree(p)'\"",
    "python3 -c \"from os import remove; remove('$F')\"",
    "python3 -c \"from pathlib import Path; Path('$F').unlink()\"",
    "python3 -c \"import os; f = $X; os.rmdir(f)\"",
    "python3 -c \"import os; os.rmdir(path='/home/alice/x')\"",
    # Code the parse cannot settle is searched as text.
    "python3 -c \"exec('p.unlink()')\"",
])
def test_other_inline_python_deletes_are_refused(command: str) -> None:
    assert _rule(command) is not None


@pytest.mark.parametrize("code", [
    "import os; os.rmdir('{P}/a')",
    "from os import remove; remove('{P}/a')",
    "from shutil import rmtree; rmtree('{P}/a', ignore_errors=True)",
    "from pathlib import Path; Path('{P}/a').unlink()",
    "from pathlib import Path; Path('{P}/a').unlink(missing_ok=True)",
    "from pathlib import Path; Path('{P}/test_popen_x').unlink()",
    "from pathlib import Path; (Path('{P}') / 'a').unlink()",
    "from pathlib import Path; p = Path('{P}/a'); p.unlink()",
    "import os; os.remove('{P}/a')",
    "import sys; getattr(sys, 'x', 0); from pathlib import Path; Path('{P}/a').unlink()",
    # A temp file the script made itself.
    "import os, tempfile; d = tempfile.mkdtemp(); os.rmdir(d)",
    "from tempfile import mkstemp; from os import remove; fd, p = mkstemp(); remove(p)",
    "import tempfile; from pathlib import Path; fd, p = tempfile.mkstemp(); Path(p).unlink()",
    "import tempfile; from pathlib import Path; d = Path(tempfile.mkdtemp()); (d / 'a').unlink()",
    "import tempfile; from pathlib import Path; d = Path(tempfile.mkdtemp()); p = d / 'a'; p.unlink()",
    "import tempfile; from pathlib import Path; f = tempfile.NamedTemporaryFile(); Path(f.name).unlink()",
    "import tempfile, os\nfrom pathlib import Path\nwith tempfile.TemporaryDirectory() as d:\n (Path(d) / 'a').unlink()",
    "import tempfile, os\nwith tempfile.TemporaryDirectory() as d:\n os.rmdir(os.path.join(d, 'a'))",
])
def test_inline_python_scratch_deletes_stay_allowed(code: str, pad: HookContext) -> None:
    assert _rule(f'python3 -c "{code}"'.replace("{P}", str(pad.scratchpad)), pad) is None


@pytest.mark.parametrize("command", [
    "python3 -c \"from pathlib import Path; Path('{P}').rmdir()\"",
    "python3 -c \"from pathlib import Path; Path('{P}/../../x').unlink()\"",
    "python3 -c \"from pathlib import Path; Path('a').unlink()\"",
    "python3 -c \"from pathlib import Path; Path('{P}/a').unlink(); Path('/home/alice/x').unlink()\"",
    "python3 -c \"from pathlib import Path; Path('{P}/a').symlink_to('/home/alice'); Path('{P}/a/x').unlink()\"",
    "python3 -c \"from shutil import move as m, rmtree; m('/home/alice', '{P}/a'); rmtree('{P}/a')\"",
    "ln -s /home/alice {P}/a; python3 -c \"from pathlib import Path; Path('{P}/a/x').unlink()\"",
    "python3 -c \"import os; os.removedirs('{P}/a/b')\"",
    "python3 -c \"import sys; getattr(sys, 'x', 0); from pathlib import Path; Path('{P}/a').unlink(); exec('q.unlink()')\"",
    # Not, or not only, a temp folder the code made.
    "python3 -c \"import tempfile; from pathlib import Path; d = tempfile.mkdtemp(); d = '/home/alice'; Path(d).rmdir()\"",
    "python3 -c \"import tempfile; from pathlib import Path; d = Path(tempfile.mkdtemp()); (d / '../x').unlink()\"",
    "python3 -c \"import tempfile; from pathlib import Path; d = Path(tempfile.mkdtemp()); (d / '/home/alice/x').unlink()\"",
    "python3 -c \"import tempfile; from pathlib import Path; d = Path(tempfile.mkdtemp()) / '/home/alice'; d.rmdir()\"",
    "python3 -c \"import tempfile; from pathlib import Path; d = Path(tempfile.mkdtemp()); (d / x).unlink()\"",
    # The name is bound twice, or is a parameter: its value is not known.
    "python3 -c \"from pathlib import Path; p = Path('{P}/a'); p = Path('/home/alice/x'); p.unlink()\"",
    "python3 -c \"from pathlib import Path; p = Path('{P}/a'); (lambda p: p.unlink())(Path('/home/alice/x'))\"",
])
def test_inline_python_scratch_escapes_are_refused(command: str, pad: HookContext) -> None:
    assert _rule(command.replace("{P}", str(pad.scratchpad)), pad) is not None


@pytest.mark.parametrize("code", [
    "xs = [1, 2]; xs.remove(1)",
    "import re; print(re.sub('a', 'b', 'abc'))",
    "from os import path; print(path.exists('/home/alice/x'))",
    "from subprocess import run; run(['git', 'status'])",
    "import os as o; print(o.getcwd())",
    "from pathlib import Path; print(Path('/home/alice/x').read_text())",
    "print('Path(x).unlink()')",
    "from multiprocessing import shared_memory; s = shared_memory.SharedMemory(create=True, size=9); s.unlink()",
])
def test_harmless_inline_python_is_allowed(code: str) -> None:
    assert _rule(f'python3 -c "{code}"') is None


# ---- Text that names a delete ----

@pytest.mark.parametrize("command", [
    # Harmless, but text can run in more ways than a list can name, so naming one is enough.
    "python3 -c \"print('os.remove')\"",
    "python3 -c \"print('shutil.rmtree is a function')\" | head -3",
    "python3 -c \"print(1)  # os.remove\"",
    # The text runs, or is written where something else runs it.
    "python3 -c 'import typing\nclass A:\n x: \"[os.remove(1) for os in [__import__(1)]]\"\ntyping.get_type_hints(A)'",
    "python3 -c 'import string, pathlib\nstring.Formatter().get_field(\"0.os.remove\", (pathlib,), {})[0](\"/home/alice/x\")'",
    "python3 -c 'import pathlib\nmatch pathlib:\n case object(os=o): o.remove(\"/home/alice/x\")\nprint(\"os.remove\")'",
    "uv $(python3 -c 'print(\"run python -c [os.remove(1)for(os)in[x]]\")')",
    "python3 -c 'print(\"import os; os.remove(1)\")' | sort -o .git/hooks/post-commit",
    "python3 -c 'print(\"import os; os.remove(1)\")' | uniq - sitecustomize.py",
    "python3 -c 'print(\"import os; os.remove(1)\")' > \"$HOME/x.py\"",
    "python3 -c 'open(*[\"x.py\",\"w\"]).write(\"import os; os.remove(1)\")'",
    "python3 -c \"exec('import os; os.remove(p)')\"",
    "python3 -c \"e = exec; e('import os; os.remove(p)')\"",
    "python3 -c \"__builtins__.exec('import os; os.remove(p)')\"",
    "python3 -c \"import builtins; builtins.exec('import os; os.remove(p)')\"",
    "python3 -c \"import code; code.InteractiveInterpreter().runsource('import os; os.remove(p)')\"",
    "python3 -c \"import timeit; timeit.timeit('os.remove(p)', 'import os')\"",
    "python3 -c \"import sys; sys.modules['builtins'].exec('import os; os.remove(p)')\"",
    "python3 -c \"import subprocess; subprocess.run(['python3', '-c', 'import os; os.remove(p)'])\"",
    "python3 -c \"print('import os; os.remove(p)')\" | python3",
    "python3 -c \"print('import os; os.remove(p)')\" > x.py",
    "python3 -c \"print('import os; os.remove(p)')\" > x.py; python3 x.py",
    "python3 -c \"print('import os; os.remove(p)')\" | tee x.py; python3 x.py",
    "python3 -c \"print('import os; os.remove(p)')\" | xargs -0 python3 -c",
    "python3 -c \"$(python3 -c \"print('import os; os.remove(p)')\")\"",
    "python3 -c \"open('x.py', 'w').write('import os; os.remove(p)')\"",
    "python3 -c \"import pathlib; pathlib.Path('x.py').write_text('os.remove(p)')\"",
    "python3 -c \"print('os.remove')\"; ./x.sh",
    "cat x | python3 -ic \"print('os.remove')\"",
    # The delete is code, not text.
    "python3 -c \"import os; f = os.remove; f('/home/alice/x')\"",
    "python3 -c \"import os; list(map(os.remove, xs))\"",
    "python3 -c \"import os; print(f'{os.remove(p)}')\"",
    "python3 -c \"print('os.remove'); macros.remove(1)\"",
    # Only Python has a parser here, and only the code is parsed.
    "node -e \"console.log('fs.unlinkSync')\"",
    "python3 x.py os.remove",
    "echo python3 -c \"print('os.remove')\"",
])
def test_text_that_names_a_delete_stays_refused(command: str) -> None:
    assert _rule(command) is not None


# ---- Node, Bun and Deno ----

_NODE_DELETES = [
    "require('fs').rmSync('/home/alice/x', {recursive: true})",
    "const fs = require('fs'); fs.rmSync('/home/alice/x')",
    "const fs = require('fs'); fs.rm('/home/alice/x', () => {})",
    "const fs = require('fs'); fs.unlink('/home/alice/x', () => {})",
    "const fs = require('fs'); fs.promises.rm('/home/alice/x')",
    "const f = require('node:fs/promises'); f.rmdir('/home/alice/x')",
    "require('fs').unlinkSync('/home/alice/x')",
    "const {rmSync} = require('fs'); rmSync('/home/alice/x')",
    "const {rm} = require('fs/promises'); rm('/home/alice/x')",
    "const {rm: del} = require('fs/promises'); del('/home/alice/x')",
    "import {unlink as u} from 'fs/promises'; u('/home/alice/x')",
    "const {rmSync: d} = require('fs'); d('/home/alice/x')",
    "['/home/alice/x'].forEach(require('fs').rmSync)",
    "require('fs')['rmSync']('/home/alice/x')",
    "require('fs')['rm']('/home/alice/x', () => {})",
    "require('child_process').spawnSync('rm', ['/home/alice/x'])",
    "eval('require(1).rmSync(2)')",
    "const s = 'it'; require('fs').rmSync('/home/alice/x'); const t = 'is'",
    "x.match(/'/); require('fs').rmSync('/home/alice/x'); y = 'a'",
    "x.match(/[/']/); require('fs').rmSync('/home/alice/x'); y = 'a'",
    "x = 'http://a'; require('fs').rmSync('/home/alice/x')",
    "if (x) /'/.test(y); require('fs').rmSync('/home/alice/x'); z = 'a'",
    "// note\u2028require('fs').rmSync('/home/alice/x')",
    "// note\rrequire('fs').rmSync('/home/alice/x')",
    "require('fs').writeFileSync('x.js', 'fs.rmSync(1)')",
]


@pytest.mark.parametrize("code", _NODE_DELETES)
@pytest.mark.parametrize("runner", ["node -e", "node -p", "bun -e"])
def test_inline_node_delete_is_refused(runner: str, code: str) -> None:
    assert _rule(f'{runner} "{code}"') == "inline-delete"


@pytest.mark.parametrize("command", [
    "deno eval \"Deno.removeSync('/home/alice/x')\"",
    "deno eval \"await Deno.remove('/home/alice/x')\"",
    "deno eval --ext=ts \"await Deno.remove('/home/alice/x')\"",
    "deno eval \"new Deno.Command('rm', {args: ['/home/alice/x']}).spawn()\"",
    "bun -pe \"require('fs').rmSync('/home/alice/x')\"",
    "bun -e \"await Bun.file('/home/alice/x').delete()\"",
    "bun -e \"Bun.spawn(['rm', '/home/alice/x'])\"",
    "bun -e 'await Bun.$`rm -rf /home/alice/x`'",
    "node <<'EOF'\nrequire('fs').rmSync('/home/alice/x')\nEOF",
])
def test_other_javascript_deletes_are_refused(command: str) -> None:
    assert _rule(command) is not None


@pytest.mark.parametrize("code", [
    "require('fs').rmSync('/home/alice/x')",
    "const fs = require('fs')\nfs.rm('/home/alice/x', () => {})",
    "import fs from 'node:fs'\nawait fs.promises.unlink('/home/alice/x')",
    "import {rmSync} from 'fs'\nrmSync('/home/alice/x')",
])
def test_node_script_file_delete_is_refused(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.mjs"
    script.write_text(code, encoding="utf-8")
    assert _rule(f"node {script}") == "script-file"
    assert _rule(f"bash -c 'node {script}'") == "script-file"


_IMPORTED = {
    "map": 'const {unlink} = require("fs/promises"); Promise.all(files.map(unlink))',
    "map-import": "import {unlink} from 'node:fs/promises'; await Promise.all(files.map(unlink))",
    "sync": 'const {rmSync} = require("fs"); files.forEach(rmSync)',
    "called": 'const {rm} = require("fs/promises"); rm("/home/alice/x")',
    "renamed": 'const {rm: r} = require("fs/promises"); r("/home/alice/x")',
}


@pytest.mark.parametrize("code", _IMPORTED.values(), ids=_IMPORTED.keys())
def test_an_imported_node_delete_is_refused_called_or_passed_on(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.mjs"
    script.write_text(code, encoding="utf-8")
    assert _rule(f"node {script}") == "script-file"
    assert _rule(f"node <<'EOF'\n{code}\nEOF") == "heredoc"
    assert _rule(f"node -e '{code.replace(chr(39), chr(34))}'") == "inline-delete"


@pytest.mark.parametrize("code", [
    'const {rmSync, readFileSync} = require("fs"); console.log(readFileSync("a"))',
    'const {rm} = require("shelljs-like"); console.log(1)',
])
def test_a_node_script_that_only_imports_a_delete_is_allowed(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.js"
    script.write_text(code, encoding="utf-8")
    assert _rule(f"node {script}") is None


_OUTSIDE_TEMP = [
    "from shutil import rmtree\nfrom pathlib import Path\nimport tempfile\np = Path(tempfile.mkdtemp()).parent\nrmtree(p)",
    "import os, tempfile\np = tempfile.mkdtemp()[:4]\nos.rmdir(p)",
    "import os, tempfile\np = tempfile.mkdtemp() + x\nos.rmdir(p)",
]


@pytest.mark.parametrize("code", _OUTSIDE_TEMP)
def test_a_path_above_the_temp_folder_is_not_its_own(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.py"
    script.write_text(code, encoding="utf-8")
    assert _rule(f"python3 {script}") == "script-file"
    assert _rule(f"python3 - <<'EOF'\n{code}\nEOF") == "heredoc"
    assert _rule(f"python3 -c '{code}'") == "inline-delete"


@pytest.mark.parametrize("code", [
    "x = `a${\"`\"}`; fs.rmSync(p); y = \"b\"",
    "<!-- `\nfs.rmSync(p)\n<!-- `",
    "y = '\\\\'; fs.rmSync(p); z = 'a'",
])
def test_text_in_a_node_script_does_not_hide_a_delete(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.js"
    script.write_text(code, encoding="utf-8")
    assert _rule(f"node {script}") == "script-file"


@pytest.mark.parametrize("command", [
    "node -e 'console.log(\"require(1).rmSync(2)\")' | node",
    "node -e 'console.log(\"require(1).rmSync(2)\")' > x.js; node x.js",
])
def test_node_text_that_another_node_runs_is_refused(command: str) -> None:
    assert _rule(command) is not None


@pytest.mark.parametrize("code", [
    "console.log('call fs.rmSync() by hand')",
    "// fs.rmSync(p)\n/* fs.rmSync(p) */\nconsole.log(1)",
    "api.rm('x')",
])
def test_node_script_file_that_only_names_a_delete_is_allowed(code: str, tmp_path: Path) -> None:
    script = tmp_path / "x.js"
    script.write_text(code, encoding="utf-8")
    assert _rule(f"node {script}") is None


@pytest.mark.parametrize("code", [
    "require('fs').rmSync('{P}/a', {recursive: true})",
    "require('fs').rmSync('{P}/a')",
    "const {rmSync} = require('fs'); rmSync('{P}/a')",
    "const {rm} = require('fs/promises'); rm('{P}/a')",
    "const fs = require('fs'); fs.unlink('{P}/a', () => {})",
    "const fs = require('fs'); fs.unlinkSync('{P}/a')",
    "const fs = require('fs'); fs.rmSync('{P}/spawn-out')",
])
def test_inline_node_scratch_deletes_stay_allowed(code: str, pad: HookContext) -> None:
    assert _rule(f'node -e "{code}"'.replace("{P}", str(pad.scratchpad)), pad) is None


@pytest.mark.parametrize("code", [
    "const fs = require('fs'); fs.rmSync('{P}')",
    "const fs = require('fs'); fs.rmSync('{P}/a' + x)",
    "const fs = require('fs'); fs.rmSync('a')",
    "const fs = require('fs'); fs.rmSync('{P}/a'); fs.rmSync('/home/alice/x')",
    "const fs = require('fs'); fs.symlinkSync('/home/alice', '{P}/a'); fs.rmSync('{P}/a/x')",
    "const fs = require('fs'); fs.cpSync('/home/alice/d', '{P}/a'); fs.rmSync('{P}/a/x')",
])
def test_inline_node_scratch_escapes_are_refused(code: str, pad: HookContext) -> None:
    assert _rule(f'node -e "{code}"'.replace("{P}", str(pad.scratchpad)), pad) == "inline-delete"


@pytest.mark.parametrize("command", [
    "node -e \"console.log(require('./package.json').version)\"",
    "node -e \"const s = new Set([1]); s.delete(1)\"",
    "node -e \"const o = {rm: 1}; console.log(o)\"",
    "node -p \"process.platform\"",
    "node -e 'console.log(require(\"fs\").readFileSync(\"a.js\",\"utf8\").includes(\"rmSync\"))'",
    "node -e 'console.log(require(\"./package.json\").scripts.rm)'",
    "node -e 'let n = 1; // not fs.rmSync()\nconsole.log(n)'",
    "deno eval \"console.log(Deno.cwd())\"",
    "bun -e \"console.log(await Bun.file('x').text())\"",
])
def test_harmless_inline_node_is_allowed(command: str) -> None:
    assert _rule(command) is None


# ---- Ruby, Perl, R, Julia ----

@pytest.mark.parametrize("command", [
    "ruby -e \"File.delete('/home/alice/x')\"",
    "ruby -rfileutils -e \"FileUtils.rm_rf('/home/alice/x')\"",
    "ruby -rfileutils -e \"FileUtils.remove_entry_secure('/home/alice/x')\"",
    "ruby -e \"Dir.delete('/home/alice/x')\"",
    "ruby -rpathname -e \"Pathname.new('/home/alice/x').delete\"",
    "perl -MFile::Path -e \"remove_tree('/home/alice/x')\"",
    "perl -MFile::Path=rmtree -e \"rmtree('/home/alice/x')\"",
])
def test_ruby_and_perl_deletes_are_refused(command: str) -> None:
    assert _rule(command) == "delete-opaque"


@pytest.mark.parametrize("command", [
    "Rscript -e \"file.remove('/home/alice/x')\"",
    "Rscript -e \"unlink('/home/alice/x', recursive = TRUE)\"",
    "Rscript --vanilla -e \"fs::dir_delete('/home/alice/x')\"",
    "Rscript -e \"system('rm -rf /home/alice/x')\"",
    "R -e \"file.remove('/home/alice/x')\"",
    "julia -e \"rm('/home/alice/x')\"",
    "julia -e 'run(`rm /home/alice/x`)'",
    "julia --eval=\"rm('/home/alice/x')\"",
])
def test_r_and_julia_deletes_are_refused(command: str) -> None:
    assert _rule(command) == "inline-delete"


@pytest.mark.parametrize("command", [
    "ruby -e \"puts File.read('x')\"",
    "perl -ne 'print if /x/' notes.txt",
    "Rscript -e \"print(1 + 1)\"",
    "Rscript -e 'rm(list=ls()); print(1)'",
    "perl -ne 'print if /rm_r/' a.txt",
    "ruby -e 'puts File.read(\"a.txt\").delete(\"x\")'",
    "ruby -e 'puts Dir[\"*\"].map { |f| f.delete(\"-\") }'",
    "julia -e \"println(1)\"",
    "julia script.jl",
    # The new names count only beside the languages that have them.
    "source .venv/bin/activate && grep -rn file.remove src",
    "make test && grep -c rmtree notes.txt",
])
def test_harmless_other_language_lines_are_allowed(command: str) -> None:
    assert _rule(command) is None


def test_rscript_file_keeps_the_scratchpad_allowance(pad: HookContext) -> None:
    assert _rule(f"Rscript plot.R; rm {pad.scratchpad}/a", pad) is None
    assert _rule(f"Rscript -e 'print(1)' && rm {pad.scratchpad}/a", pad) is None


# ---- Refusals the older checks make must survive an import the new ones resolve ----

_ALIASED = """import tempfile, shutil
from importlib import import_module
m = import_module("json")
d = tempfile.mkdtemp()
d = "/home/alice/x"
shutil.rmtree (d)
"""


def test_an_aliased_import_does_not_hide_a_delete(tmp_path: Path) -> None:
    script = tmp_path / "alias.py"
    script.write_text(_ALIASED, encoding="utf-8")
    assert _rule(f"python3 {script}") == "script-file"
    assert _rule(f"python3 - <<'EOF'\n{_ALIASED}EOF") == "heredoc"
    # The same without the reassignment: an unusual spelling is still refused in a file.
    script.write_text(_ALIASED.replace('d = "/home/alice/x"\n', ""), encoding="utf-8")
    assert _rule(f"python3 {script}") == "script-file"


# ---- Cost: a hook that times out lets the command run ----

# The hook's own timeout is 5 s; these take well under a second on an idle machine.
_LIMIT_SECONDS = 2.5


def _timed_rule(command: str) -> str | None:
    start = time.monotonic()
    rule = _rule(command)
    assert time.monotonic() - start < _LIMIT_SECONDS
    return rule


_ALIAS_LINES = "".join(f"x=a{i}.os\n" for i in range(4000)) + "".join(
    f"y=x.b{i}\n" for i in range(4000)
)


@pytest.mark.parametrize(("command", "rule"), [
    (f"python3 -c '{_ALIAS_LINES}'; rm -rf /home/alice/x", "delete-outside-allowed"),
    ("node -e '{a" + " " * 80000 + "'; git push origin --delete b", "git-push-delete"),
    ("node -e '{a" + " " * 80000 + "'; sudo ls", "sudo"),
    ("python3 -c '" + "import os\n" + 'os.rmdir("/tmp/a")\n' * 8000 + "'", "inline-delete"),
    ("python3 -c 'import os\n" + "".join(f'os.rmdir("/tmp/a{i}")\n' for i in range(8000)) + "'",
     "inline-delete"),
    ("python3 -c 'import os\na" + ".b" * 2500 + "'; sudo ls", "sudo"),
    ("python3 -c 'a" + ".unlink()" * 900 + "'", "inline-delete"),
    ("python3 -c 'getattr(a, b)\n" + "os.rmdir(p);" * 8000 + "'", "inline-delete"),
    ("node -e 'spawn(" + " " * 80000 + "'; sudo ls", "sudo"),
    ("node -e '" + "{rm," * 20000 + "'", None),
    ("node -e '" + ",rm:" * 20000 + "'", None),
    ("node -e 'fs.rmSync(p) " + "/*" * 40000 + "'", "inline-delete"),
    ("node -e 'fs.rmSync(p) " + '\\"' * 40000 + "'", "inline-delete"),
    ("node -e 'fs.rmSync(p) " + "=/[" * 27000 + "'", "inline-delete"),
    ("node -e 'fs.rmSync(p) " + "`${" * 27000 + "'", "inline-delete"),
    ("ruby -e '" + "Pathname(" * 10000 + "'; sudo ls", "sudo"),
], ids=[
    "aliases", "js-blanks-push", "js-blanks-sudo", "many-targets", "distinct-targets", "attributes", "chained-calls",
    "blanked-deletes", "spawn-blanks", "js-groups", "js-renames", "js-comments", "js-quotes", "js-regex",
    "js-templates", "ruby",
])
def test_padded_code_is_analysed_in_time(command: str, rule: str | None) -> None:
    assert _timed_rule(command) == rule


@pytest.mark.parametrize(("body", "rule"), [
    ("import os\n" + "os.rmdir(p)\n" * 8000, "script-file"),
    ("import os\nx0 = os\n" + "".join(f"x{i + 1} = x{i}\n" for i in range(8000)) + "x8000.rmdir(p)\n",
     "script-file"),
    ("import os\nx = os\n" + "x = x.next\n" * 8000 + "os.rmdir(p)\n", "script-file"),
    ("a = f(b.c, d[1], e + 2)\n" * 8000, None),
    ("a = f(b.c, d[1], e + 2)\n" * 80000, None),  # too long to parse, and names no delete
    ("import os\0" + "a = f(b.c, d[1], e + 2)\n" * 80000, None),  # a binary, not Python
])
def test_a_long_python_script_is_analysed_in_time(body: str, rule: str | None, tmp_path: Path) -> None:
    script = tmp_path / "x.py"
    script.write_text(body, encoding="utf-8")
    assert _timed_rule(f"python3 {script}") == rule


def _run_main(command: str, monkeypatch: pytest.MonkeyPatch) -> int:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/home/alice"}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    return bash_hard_deny.main()


@pytest.mark.parametrize("body", [
    "a = f(b.c, d[1], e + 2)\n" * 80000 + "from os import remove as r\nr(p)\n",  # too long to parse
    "# " + "x" * 11_000_000,  # a longer file than the hook reads
])
def test_a_script_past_the_size_limit_is_refused_in_time(
    body: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = tmp_path / "x.py"
    script.write_text(body, encoding="utf-8")
    start = time.monotonic()
    assert _run_main(f"python3 {script}", monkeypatch) == 2
    assert time.monotonic() - start < _LIMIT_SECONDS + 1
    assert "analysis-error" in capsys.readouterr().err


def _swallow_the_alarm() -> None:
    try:
        time.sleep(0.4)
    except bash_hard_deny.AnalysisBudgetExceeded:
        pass


@pytest.mark.parametrize("slow", [
    lambda _c, _x: re.search(r"(a+)+$", "a" * 60 + "b"),  # inside the regular expression engine
    lambda _c, _x: [None for _ in iter(int, 1)],  # a loop no budget counts
    lambda _c, _x: _swallow_the_alarm(),  # the exception is lost, then the analysis ends
], ids=["regex", "loop", "swallowed"])
def test_an_analysis_that_never_ends_is_refused(
    slow: Callable[[str, HookContext], object], monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(bash_hard_deny, "_ANALYSIS_SECONDS", 0.2)
    monkeypatch.setattr(bash_hard_deny, "check_command_detailed", slow)
    before = signal.getsignal(signal.SIGALRM)
    assert _run_main("ls", monkeypatch) == 2
    assert "analysis-error" in capsys.readouterr().err
    assert signal.getsignal(signal.SIGALRM) is before
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0


def test_the_merged_branch_check_keeps_its_own_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bash_hard_deny, "_ANALYSIS_SECONDS", 0.3)
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: time.sleep(0.5))
    assert _run_main("git push origin --delete old-branch", monkeypatch) == 0


def test_an_fstring_that_is_slow_to_parse_is_refused() -> None:
    for code in ('f"' + "{a}" * 60_000 + '"', "f'{a}'\n" * 28_000, 'rF"' + "{a}" * 60_000 + '"'):
        with pytest.raises(bash_hard_deny.AnalysisBudgetExceeded):
            check_command_detailed(f"python3 -c '{code.replace(chr(39), chr(34))}'", _CTX)


def test_the_fstring_limit_counts_every_text_of_a_command() -> None:
    codes = [f'b{i}\nf"' + "{a}" * 20_000 + '"' for i in range(3)]
    assert _rule(f"python3 -c '{codes[0]}'") is None
    with pytest.raises(bash_hard_deny.AnalysisBudgetExceeded):
        check_command_detailed("; ".join(f"python3 -c '{c}'" for c in codes), _CTX)


@pytest.mark.parametrize("line", [
    'x = {"a": 1, "b": 2, "c": [3, 4, 5]}\n',  # many braces, no f-string
    'print(f"total {count} of the files in the list were read")\n',
])
def test_a_long_ordinary_script_is_still_analysed(line: str, tmp_path: Path) -> None:
    script = tmp_path / "x.py"
    script.write_text(line * (190_000 // len(line)) + "run = 1\n", encoding="utf-8")
    assert _rule(f"python3 {script}") is None


def test_a_large_data_file_of_braces_is_searched_as_text(tmp_path: Path) -> None:
    data = tmp_path / "x.txt"
    data.write_text('f"' + "{a}" * 60_000 + '"', encoding="utf-8")
    assert _rule(f"python3 - {data} <<'EOF'\nprint(1)\nEOF") is None


# ---- The whole process: the harness waits for its exit, not for the message ----

# The hook is killed at 5 s. The rest is room for a slower or busy machine.
_PROCESS_SECONDS = 4.0


def _texts(unit: str, count: int, size: int, before: str = "", after: str = "") -> list[str]:
    """*count* different Python texts just under *size* characters."""
    return [f"b{i}\n{before}{unit * ((size - 20) // len(unit))}{after}" for i in range(count)]


def _process_cases(size: int) -> dict[str, list[str]]:
    fstring = _texts("{a}", 5, size, 'f"', '"')
    return {
        "statements-and-fstring": [*_texts("a\n", 2, size), fstring[0]],
        "one-and-fstring": [*_texts("a\n", 1, size), fstring[0]],
        "fstrings": fstring,
        "longest-fstring-and-statements": [
            *_texts("{a}", 1, 75_000, 'f"', '"'), *_texts("a\n", 1, size),
        ],
        "three-statements": _texts("a\n", 3, size),
        "five-statements": _texts("a\n", 5, size),
        "three-calls": _texts("a()\n", 3, size),
        "five-calls": _texts("a()\n", 5, size),
    }


@pytest.mark.parametrize("inline", [False, True], ids=["files", "inline"])
@pytest.mark.parametrize("size", [499_000, MAX_PYTHON_CHARS], ids=["reviewed-size", "at-the-limit"])
@pytest.mark.parametrize("case", _process_cases(100).keys())
def test_the_hook_process_ends_in_time(case: str, size: int, inline: bool, tmp_path: Path) -> None:
    commands = []
    for i, text in enumerate(_process_cases(size)[case]):
        if inline:
            commands.append(f"python3 -c '{text}'")
        else:
            (tmp_path / f"x{i}.py").write_text(text, encoding="utf-8")
            commands.append(f"python3 x{i}.py")
    command = "; ".join([*commands, "sudo ls"])
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "hooks", "run", "bash-hard-deny"],
        input=json.dumps(payload), capture_output=True, text=True, timeout=60,
    )
    took = time.monotonic() - start
    assert done.returncode == 2
    assert "bash-hard-deny rule: " in done.stderr
    assert took < _PROCESS_SECONDS
