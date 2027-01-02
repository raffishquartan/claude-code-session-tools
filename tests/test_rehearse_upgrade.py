"""The upgrade from 6.14.1, with both releases installed. About half a minute; needs the packages in uv's cache and the tag in this clone."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "rehearse_upgrade.py"


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_the_upgrade_from_the_oldest_release_in_use() -> None:
    done = subprocess.run(
        [sys.executable, str(SCRIPT)], env={**os.environ, "UV_OFFLINE": "1"}, capture_output=True, text=True, timeout=600, check=False,
    )
    if done.returncode == 3:
        pytest.skip(f"cannot be installed here: {done.stderr.splitlines()[0]}")
    assert done.returncode == 0, done.stdout + done.stderr


def test_it_stops_when_a_place_is_outside_its_folder(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("rehearse_upgrade", SCRIPT)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    sys.modules["rehearse_upgrade"] = script
    spec.loader.exec_module(script)
    rehearsal = script.Rehearsal(tmp_path / "base")
    rehearsal.home.mkdir(parents=True)
    rehearsal.data.symlink_to(tmp_path)
    with pytest.raises(script.Stop, match="CCST_DATA_HOME"):
        rehearsal.environment("old")
