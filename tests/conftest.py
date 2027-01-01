import os
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


@pytest.fixture
def tmp_hooks_dir(tmp_path: Path) -> Path:
    """Temp directory standing in for ~/.cache/claude/logs/."""
    d = tmp_path / "hooks"
    d.mkdir(mode=0o700)
    return d


@pytest.fixture(autouse=True)
def _hard_deny_returns_instead_of_exiting(monkeypatch):
    """bash-hard-deny ends its process as soon as a refusal is printed and logged. In-process tests
    read main()'s return value instead; tests that start the hook as a process see the real exit."""
    monkeypatch.setattr("hooks.bash_hard_deny._exit_now", lambda _code: None)


@pytest.fixture(autouse=True)
def _no_other_claude_processes(monkeypatch, tmp_path_factory):
    """The occupancy check runs `pgrep -x claude` and counts a process it cannot inspect as
    occupying the project. Other tests run stand-ins named `claude`, which exit at any moment, so
    every test gets a `pgrep` that finds nothing. Tests of the check put their own first on PATH."""
    bin_dir = tmp_path_factory.mktemp("no-claude-bin")
    pgrep = bin_dir / "pgrep"
    pgrep.write_text("#!/bin/sh\nexit 1\n")
    pgrep.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


@pytest.fixture(autouse=True)
def _no_real_security_review(monkeypatch):
    """The hard-deny hook reviews what its rules allow: no test may call a real model."""
    monkeypatch.setenv("CCST_CLAUDE_BIN", "/nonexistent/claude")
    monkeypatch.delenv("CCST_REVIEW_BLOCK", raising=False)
    # A command the review could not check is asked about. Tests of the rules need their own answer.
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "allow")


@pytest.fixture(autouse=True)
def _clean_session_root_env(monkeypatch, tmp_path_factory):
    """Make sure no inherited env vars from the developer's shell leak into
    tests. Tests that need roots set must do so explicitly.

    CCST_NO_AUTO_SYNC=1 is set for the whole suite, not cleared: ccst's
    main() auto-applies `install-everything` when the installed version
    doesn't match the recorded sync marker, and dozens of tests reach main()
    either in-process or through `subprocess.run([sys.executable, "-m",
    "cc_session_tools.cli.ccst", ...])`. monkeypatch.setenv mutates
    os.environ, which those subprocesses inherit, so this one fixture covers
    both groups. Tests that exercise auto-sync on purpose delete the var
    themselves after redirecting HOME, CCST_DATA_HOME and CCST_SESSIONS_DIR
    at tmp_path.
    """
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", raising=False)
    monkeypatch.delenv("CCX_DEBUG", raising=False)
    # Tests may run inside a ccd/ccr session; no hook test may write into that session's folder.
    monkeypatch.delenv("CLD_SESSION_DIR", raising=False)
    # The developer's own gate settings change what the gate tests see.
    for name in (
        "CCST_CONFIRM_8DIGIT_EXCEPTIONS",
        "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS",
        "CCST_GATE_BRANCH_PUSHES",
        "CCST_GATE_PROTECTED_BRANCHES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    # install-everything adds git hooks by default, and the developer's global git configuration can
    # name their real hooks folder. Tests of the hooks turn the step on and set a configuration of their own.
    monkeypatch.setenv("CCST_GIT_HOOKS", "0")
    git_config = tmp_path_factory.mktemp("git-config") / "config"
    # Without this setting git reads the ignore file in the developer's home, and install-everything would write to it.
    git_config.write_text(f'[core]\n\texcludesFile = "{git_config.with_name("ignore")}"\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_config))
    monkeypatch.setenv("CCST_GIT_IGNORE", "0")
    # The update notice spawns a lookup child when stderr is a terminal (e.g. `pytest -s`),
    # which would reach real PyPI and the real store. Off for the whole suite, in-process
    # and in subprocesses alike; tests of the notice pass env= explicitly.
    monkeypatch.setenv("CCST_NO_UPDATE_CHECK", "1")
    # install-everything / claude-md install write block hashes and backups to sessions.db;
    # point the data home at a throwaway directory so no test reaches the real store. Tests that care
    # about the location override this themselves.
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path_factory.mktemp("data-home")))
    # telemetry_store computes its default directory at import time, before CCST_DATA_HOME
    # above takes effect, and bash-hard-deny logs every refusal. Point telemetry at a
    # throwaway directory so no hook test writes to the real telemetry.db.
    monkeypatch.setenv("CCST_HOOKS_DIR", str(tmp_path_factory.mktemp("hooks-dir")))
    # Never let a test reach the real Telegram API. `notify.send_telegram`'s
    # `post` parameter defaults to a live HTTPS POST, and both it and every
    # `notify_push`/`notify_suspended` caller default to the real
    # `notify.push_outcome`/`notify.suspended` - so any test that exercises
    # the scheduler worker without explicitly stubbing that callable would
    # otherwise fall through to a genuine send on any machine with real
    # credentials in the environment or ~/.creds (see incident: several
    # pre-existing test_worker.py cases forgot to pass notify_push=, sending
    # real pushes to a real phone on every `pytest` run on a dev machine with
    # working creds). Deleting the env vars AND pointing CCCS_CREDS_PATH at a
    # path that cannot exist makes `notify._credentials()` return None
    # unconditionally, so `send_telegram` always short-circuits to `False`
    # before ever calling `post` - a structural guarantee, not reliant on any
    # individual test remembering to stub the poster.
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setenv("CCCS_CREDS_PATH", "/nonexistent/ccst-tests-must-not-read-real-creds")
