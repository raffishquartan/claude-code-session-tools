"""bash-hard-deny: `find`'s `{}` inside another word, and a script run after `cd dir &&`
(change close-find-placeholder-and-cd-gaps). Every string is only analysed, never run."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from hooks.bash_hard_deny import HookContext, check_command_detailed

_OUTSIDE = "/home/alice/project"
_SHARED = Path(os.path.realpath("/tmp"))


def _verdict(command: str, cwd: str) -> str | None:
    denial = check_command_detailed(command, HookContext(cwd=cwd, shared_tmp=_SHARED))
    return None if denial is None else denial.rule


@pytest.mark.parametrize("command", [
    f"find {_OUTSIDE} -exec sh -c 'rm {{}}' \\;",
    f"find {_OUTSIDE} -exec bash -c 'rm -rf -- \"{{}}\"' \\;",
    f"find {_OUTSIDE} -exec rm {{}}.bak \\;",
    f"find {_OUTSIDE} -exec sh -c 'rm ./{{}}' \\;",
])
def test_a_target_holding_finds_placeholder_is_refused_even_from_tmp(command: str) -> None:
    assert _verdict(command, str(_SHARED)) is not None


@pytest.mark.parametrize("command", ["find {D}/build -exec rm {{}} \\;", "find {D}/build -delete"])
def test_a_find_that_deletes_under_tmp_is_still_allowed(command: str, tmp_path: Path) -> None:
    (tmp_path / "build").mkdir()
    shared = Path(os.path.realpath(tmp_path))
    ctx = HookContext(cwd=str(shared), shared_tmp=shared)
    assert check_command_detailed(command.format(D=shared), ctx) is None


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "tools" / "deeper").mkdir(parents=True)
    (tmp_path / "with space").mkdir()
    for sub in ("tools", "tools/deeper", "with space"):
        (tmp_path / sub / "bad.py").write_text("import shutil\nshutil.rmtree('build')\n")
        (tmp_path / sub / "bad.sh").write_text("#!/bin/bash\nrm -rf build\n")
        (tmp_path / sub / "bad.sh").chmod(0o755)
    (tmp_path / "tools" / "good.py").write_text("print('hello')\n")
    return tmp_path


@pytest.mark.parametrize("command", [
    "cd tools && python3 bad.py",
    "cd {D}/tools && bash bad.sh",
    "cd tools && ./bad.sh",
    "cd tools && cd deeper && python3 bad.py",
    "cd 'with space' && python3 bad.py",
    'cd "with space" && bash bad.sh',
    "cd tools && ls && uv run python bad.py",
])
def test_a_script_after_a_leading_cd_is_read(command: str, repo: Path) -> None:
    assert _verdict(command.replace("{D}", str(repo)), str(repo)) == "script-file"


@pytest.mark.parametrize("command", [
    "cd tools && python3 good.py",
    "cd nowhere && python3 bad.py",
    "cd $DIR && python3 bad.py",
    "cd - && python3 bad.py",
    "cd tools; python3 bad.py",
])
def test_no_directory_is_guessed_otherwise(command: str, repo: Path) -> None:
    assert _verdict(command, str(repo)) is None


def test_following_a_cd_never_stops_the_starting_folder_being_read(repo: Path) -> None:
    (repo / "here.py").write_text("import shutil\nshutil.rmtree('build')\n")
    command = "cd tools && ls; cd .. && python3 here.py"
    assert _verdict(command, str(repo)) == "script-file"


@pytest.mark.parametrize("command", [
    f"find {_OUTSIDE} -exec mv {{}} x \\;",
    f"find {_OUTSIDE} -exec sh -c 'mv {{}} x' \\;",
])
def test_a_move_of_finds_placeholder_into_the_temp_root_is_refused(command: str) -> None:
    ctx = HookContext(cwd=str(_SHARED), shared_tmp=_SHARED, temp_root=_SHARED)
    assert check_command_detailed(command, ctx) is not None


@pytest.mark.parametrize("command", [
    f"cd {_SHARED} && find {_OUTSIDE} -exec mv {{}} x \\;",
    f"find {_OUTSIDE} -exec sh -c 'cd {_SHARED} && mv {{}} x' \\;",
])
def test_a_move_of_finds_placeholder_after_a_cd_is_refused(command: str) -> None:
    ctx = HookContext(cwd=_OUTSIDE, shared_tmp=_SHARED, temp_root=_SHARED)
    assert check_command_detailed(command, ctx) is not None


def test_inline_python_naming_finds_placeholder_is_refused() -> None:
    command = f"find ../home -exec python3 -c 'import os; os.remove(\"{_SHARED}/{{}}\")' \\;"
    assert _verdict(command, str(_SHARED)) is not None


def test_a_failed_cd_does_not_stop_the_starting_folder_being_read(repo: Path) -> None:
    (repo / "here.py").write_text("import shutil\nshutil.rmtree('build')\n")
    assert _verdict("cd nowhere && ls; python3 here.py", str(repo)) == "script-file"


def test_an_unknown_cd_still_reads_the_starting_folder(repo: Path) -> None:
    (repo / "here.py").write_text("import shutil\nshutil.rmtree('build')\n")
    assert _verdict("cd $DIR && python3 here.py", str(repo)) == "script-file"
