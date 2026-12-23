"""bash-hard-deny: deletes written in Python, Node, Ruby, Perl, R and Julia (change
refuse-deletes-in-other-languages). Every string is only analysed, never run."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import HookContext, check_command_detailed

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
])
def test_harmless_inline_python_is_allowed(code: str) -> None:
    assert _rule(f'python3 -c "{code}"') is None


# ---- Inline Python that only names a delete ----

@pytest.mark.parametrize("command", [
    "python3 -c \"print('os.remove')\"",
    "python3 -c \"print('shutil.rmtree is a function')\" | head -3",
    "python3 -c \"import sys; print(sys.stdin.read().count('os.unlink'))\"",
    "cd /home/alice && python3 -c \"import re; print(re.findall('os.remove', open('x.py').read()))\"",
    "python3 -c \"print(1)  # os.remove\"",
])
def test_inline_python_that_only_names_a_delete_is_allowed(command: str) -> None:
    assert _rule(command) is None


@pytest.mark.parametrize("command", [
    # The text can run.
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
def test_text_that_may_run_stays_refused(command: str) -> None:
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
    "perl -MFile::Path -e \"remove_tree('/home/alice/x')\"",
    "perl -MFile::Path=rmtree -e \"rmtree('/home/alice/x')\"",
    "Rscript -e \"file.remove('/home/alice/x')\"",
    "Rscript -e \"unlink('/home/alice/x', recursive = TRUE)\"",
    "Rscript --vanilla -e \"fs::dir_delete('/home/alice/x')\"",
    "R -e \"file.remove('/home/alice/x')\"",
    "julia -e \"rm('/home/alice/x')\"",
    "julia --eval=\"rm('/home/alice/x')\"",
])
def test_other_language_delete_is_refused(command: str) -> None:
    assert _rule(command) == "delete-opaque"


@pytest.mark.parametrize("command", [
    "ruby -e \"puts File.read('x')\"",
    "perl -ne 'print if /x/' notes.txt",
    "Rscript -e \"print(1 + 1)\"",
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


# ---- Cost: a hook that times out lets the command run ----

@pytest.mark.parametrize("body", [
    "import os\n" + "os.rmdir(p)\n" * 8000,
    "import os\nx0 = os\n" + "".join(f"x{i + 1} = x{i}\n" for i in range(8000)) + "x8000.rmdir(p)\n",
    "import os\nx = os\n" + "x = x.next\n" * 8000 + "os.rmdir(p)\n",
])
def test_a_long_python_script_is_analysed_in_time(body: str, tmp_path: Path) -> None:
    script = tmp_path / "x.py"
    script.write_text(body, encoding="utf-8")
    start = time.monotonic()
    assert _rule(f"python3 {script}") == "script-file"
    assert time.monotonic() - start < 3


@pytest.mark.parametrize("code", [",rm:" * 20000, "{rm," * 20000, "$" * 80000])
def test_long_inline_javascript_is_analysed_in_time(code: str) -> None:
    start = time.monotonic()
    _rule(f"node -e '{code}'")
    assert time.monotonic() - start < 3
