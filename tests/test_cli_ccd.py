from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from cc_session_tools.cli import ccd
from cc_session_tools.lib import sessions_db
from cc_session_tools.lib.sessions import session_tag, transcript_dir_for_project


@pytest.fixture
def captured_launch(monkeypatch):
    captured: dict = {}

    def fake_launch(cmd, env):
        captured["cmd"] = list(cmd)
        captured["env"] = dict(env)

    monkeypatch.setattr(ccd, "launch_claude", fake_launch)
    return captured


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    # Redirect sessions.db so transcript lookup is hermetic and never reads
    # the developer's real ~/.local/share/claude/sessions.db.
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    return home


def _write_transcript(proj: Path, basename: str, *, user_typed: bool) -> Path:
    """Fabricate a JSONL transcript for `basename` under proj's transcript dir.

    user_typed=True  -> contains a real typed message (is_empty_session -> False).
    user_typed=False -> contains only a SessionStart hook record (still "empty").
    """
    t_dir = transcript_dir_for_project(proj)
    t_dir.mkdir(parents=True, exist_ok=True)
    stem = f"uuid-{basename}"
    sessions_db.write_tag(stem, session_tag(basename) or basename)
    if user_typed:
        rec = {"type": "user", "message": {"content": "do the thing"}}
    else:
        rec = {
            "type": "user",
            "isMeta": True,
            "message": {"content": "<command-name>SessionStart</command-name>"},
        }
    jsonl = t_dir / f"{stem}.jsonl"
    jsonl.write_text(json.dumps(rec) + "\n")
    return jsonl


def _set_repo_root(monkeypatch, path: Path) -> None:
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(path))


def _set_proj_root(monkeypatch, path: Path) -> None:
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(path))


def test_ccd_creates_session_dir_and_launches_claude(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)

    monkeypatch.chdir(proj)
    # Bypass strict-root prompts (proj is under repos, not the strict root).
    rc = ccd.main(["mytag"])
    assert rc == 0

    cmd = captured_launch["cmd"]
    assert cmd[0] == "claude"
    assert "-n" in cmd
    name_idx = cmd.index("-n") + 1
    session_name = cmd[name_idx]
    assert session_name.endswith("-mytag")
    assert "--remote-control" in cmd
    rc_idx = cmd.index("--remote-control") + 1
    assert cmd[rc_idx] == session_name

    sess_dir = proj / "cc-sessions" / session_name
    assert sess_dir.is_dir()
    assert (sess_dir / "working").is_dir()
    assert (sess_dir / "out").is_dir()


def test_ccd_sets_env_vars_for_session_start_hook(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    ccd.main(["mytag"])

    env = captured_launch["env"]
    assert env["CLD_SESSION_TAG"] == "mytag"
    assert env["CLD_SESSION_MODE"] == "new"
    assert Path(env["CLD_SESSION_DIR"]).is_absolute()
    assert env["CLD_SESSION_DIR"].endswith("-mytag")
    # Project is direct child of repos root => task list id = project name.
    assert env["CLAUDE_CODE_TASK_LIST_ID"] == "myproj"
    # Required on Claude Code >=2.1.233 for TodoWrite/Task* tools to be visible
    # on newer models (Opus 4.8, Sonnet 5, Fable 5, Mythos 5+).
    assert env["CLAUDE_CODE_ENABLE_TODO_TOOLS"] == "1"


def test_ccd_does_not_set_task_list_id_when_outside_roots(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    repos = tmp_path / "repos"
    repos.mkdir()
    _set_repo_root(monkeypatch, repos)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    rc = ccd.main(["--force", "mytag"])
    assert rc == 0
    assert "CLAUDE_CODE_TASK_LIST_ID" not in captured_launch["env"]
    # CLAUDE_CODE_ENABLE_TODO_TOOLS is unconditional - task tools should be
    # available even without a resolved task list id.
    assert captured_launch["env"]["CLAUDE_CODE_ENABLE_TODO_TOOLS"] == "1"


def test_ccd_chdirs_to_resolved_real_path_before_launch(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    """ccd must chdir to the canonical, symlink-resolved project path before
    launching `claude`, so Claude Code records its ~/.claude/projects/<encoded-cwd>/
    key against the canonical path (matches the original bash `cd "$real_pwd"`)."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)

    # Approach via a symlink to verify resolution to the real path.
    link = tmp_path / "link-to-proj"
    link.symlink_to(proj)
    monkeypatch.chdir(link)

    captured_chdir: list[Path] = []
    real_chdir = __import__("os").chdir

    def fake_chdir(p):
        captured_chdir.append(Path(p))
        real_chdir(p)

    monkeypatch.setattr("os.chdir", fake_chdir)

    rc = ccd.main(["mytag"])
    assert rc == 0
    # ccd should have chdir'd to the canonical resolved path, not the symlink.
    assert captured_chdir, "ccd did not call os.chdir before launch"
    assert captured_chdir[-1] == proj.resolve()


def test_ccd_strict_root_missing_prefix_offers_prompt_before_validation(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    """Under the strict (PROJ) root, a tag missing the '<project>-' prefix
    must trigger the missing-prefix prompt rather than failing validation
    outright. If the user accepts ('y'), the prompt prepends the project
    name and the session is created with the corrected tag."""
    proj_root = tmp_path / "cc-claude-code"
    proj = proj_root / "sandbox"
    proj.mkdir(parents=True)
    _set_proj_root(monkeypatch, proj_root)
    monkeypatch.chdir(proj)

    # Simulate the user typing 'y' to accept the suggested 'sandbox-' prefix.
    monkeypatch.setattr("builtins.input", lambda: "y")

    rc = ccd.main(["test-claude-usage-skill"])
    assert rc == 0, capsys.readouterr().err

    cmd = captured_launch["cmd"]
    name_idx = cmd.index("-n") + 1
    session_name = cmd[name_idx]
    # Tag was corrected from "test-claude-usage-skill" to "sandbox-test-claude-usage-skill"
    assert session_name.endswith("-sandbox-test-claude-usage-skill")

    # The prompt's user-facing text should have explained what happened.
    err = capsys.readouterr().err
    assert "not a recognised project" in err or "prepend the current project" in err


def test_ccd_strict_root_missing_prefix_decline_exits_without_validation_error(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    """If the user declines the missing-prefix prompt, ccd exits cleanly
    rather than falling through to a less helpful 'validation failed'
    message."""
    proj_root = tmp_path / "cc-claude-code"
    proj = proj_root / "sandbox"
    proj.mkdir(parents=True)
    _set_proj_root(monkeypatch, proj_root)
    monkeypatch.chdir(proj)

    monkeypatch.setattr("builtins.input", lambda: "n")

    with pytest.raises(SystemExit) as exc_info:
        ccd.main(["test-claude-usage-skill"])
    assert exc_info.value.code == 1

    err = capsys.readouterr().err
    # We must NOT have shown the noisy validation-failed error before the prompt.
    assert "validation failed" not in err


def test_ccd_rejects_duplicate_session_that_received_user_input(
    fake_home, tmp_path, monkeypatch, capsys, captured_launch
):
    """A leftover dir whose transcript shows real user input is a genuine
    duplicate: ccd must refuse and point at ccr."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    date_str = datetime.now().strftime("%Y%m%d")
    basename = f"{date_str}-mytag"
    (proj / "cc-sessions" / basename).mkdir(parents=True)
    _write_transcript(proj, basename, user_typed=True)

    rc = ccd.main(["mytag"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "already started today" in err
    assert "ccr" in err  # remediation hint


def test_ccd_reuses_empty_session_dir_with_no_transcript(
    fake_home, tmp_path, monkeypatch, capsys, captured_launch
):
    """A leftover scaffold dir from a session that never started (no transcript,
    e.g. claude aborted on a malformed settings.json) must be reusable - it is
    the only way to recover, since ccr cannot resume a non-existent transcript."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    date_str = datetime.now().strftime("%Y%m%d")
    existing = proj / "cc-sessions" / f"{date_str}-mytag"
    (existing / "working").mkdir(parents=True)
    (existing / "out").mkdir(parents=True)

    rc = ccd.main(["mytag"])
    assert rc == 0, capsys.readouterr().err
    # Launched claude for the reused session name.
    cmd = captured_launch["cmd"]
    assert cmd[cmd.index("-n") + 1] == f"{date_str}-mytag"
    # Scaffold dirs still present (mkdir exist_ok did not blow up).
    assert (existing / "working").is_dir()
    assert (existing / "out").is_dir()


def test_ccd_reuses_session_dir_with_only_hook_transcript(
    fake_home, tmp_path, monkeypatch, capsys, captured_launch
):
    """A dir whose transcript holds only SessionStart hook output (no user-typed
    message) counts as empty and is reused rather than blocking the tag."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    date_str = datetime.now().strftime("%Y%m%d")
    basename = f"{date_str}-mytag"
    (proj / "cc-sessions" / basename).mkdir(parents=True)
    _write_transcript(proj, basename, user_typed=False)

    rc = ccd.main(["mytag"])
    assert rc == 0, capsys.readouterr().err
    assert captured_launch["cmd"][0] == "claude"


def test_cld_session_dir_is_absolute(fake_home, tmp_path, monkeypatch, captured_launch):
    """CLD_SESSION_DIR must be an absolute path regardless of working directory."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)
    ccd.main(["mytag"])
    env = captured_launch["env"]
    assert Path(env["CLD_SESSION_DIR"]).is_absolute()


def test_ccd_passes_no_add_dir_flags_when_roots_configured(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    """Claude Code prompts for every untrusted --add-dir folder at startup, so ccd never
    passes one; sibling-project access comes from settings.json additionalDirectories."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    sibling = repos / "siblingproj"
    proj.mkdir(parents=True)
    sibling.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    rc = ccd.main(["mytag"])
    assert rc == 0
    assert "--add-dir" not in captured_launch["cmd"]


def test_ccd_forwards_extra_args_without_adding_dir_flags(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    rc = ccd.main(["mytag", "--model", "opus"])
    assert rc == 0
    cmd = captured_launch["cmd"]
    assert cmd[-2:] == ["--model", "opus"]
    assert "--add-dir" not in cmd


def test_ccd_launches_when_roots_not_configured(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    """No CLAUDE_SESSION_TOOLS_*_ROOT configured must not crash ccd."""
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", raising=False)
    proj = tmp_path / "myproj"
    proj.mkdir()
    monkeypatch.chdir(proj)

    rc = ccd.main(["--force", "mytag"])
    assert rc == 0
    # Unconfigured roots also means id_for_project() can't resolve a task list id -
    # RootsConfigError there must be swallowed the same way, not left to crash ccd.
    assert "CLAUDE_CODE_TASK_LIST_ID" not in captured_launch["env"]


def test_ccd_does_not_write_a_sessions_db_row(fake_home, tmp_path, monkeypatch, captured_launch):
    """As of 3.0.0, a sessions.db row's key includes the session's real uuid, which Claude
    Code only assigns after ccd execs into `claude` - ccd itself cannot write a row. The
    SessionStart hook (session_tag.py) is the sole writer of the first row; this asserts
    ccd no longer inserts a placeholder ahead of it."""
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    rc = ccd.main(["ccd-db-test"])

    assert rc == 0
    assert "cmd" in captured_launch  # ccd launched claude
    db_path = tmp_path / "db" / "sessions.db"
    assert not db_path.exists() or sessions_db.list_sessions(path=db_path) == []


def _write_settings(home: Path, *additional_dirs: str) -> None:
    (home / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"additionalDirectories": list(additional_dirs)}})
    )


def _hint_lines(err: str) -> list[str]:
    return [line for line in err.splitlines() if "additionalDirectories" in line]


def test_ccd_hints_when_a_root_is_not_covered(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    _write_settings(fake_home, str(tmp_path / "elsewhere"))
    monkeypatch.chdir(proj)

    rc = ccd.main(["mytag"])

    assert rc == 0
    assert "cmd" in captured_launch
    hints = _hint_lines(capsys.readouterr().err)
    assert len(hints) == 1
    assert str(repos.resolve()) in hints[0]


def test_ccd_does_not_hint_when_every_root_is_covered(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    _write_settings(fake_home, str(tmp_path))
    monkeypatch.chdir(proj)

    assert ccd.main(["mytag"]) == 0
    assert _hint_lines(capsys.readouterr().err) == []


def test_ccd_hints_only_for_the_uncovered_one_of_two_roots(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    repos = tmp_path / "repos"
    cc = tmp_path / "cc"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    cc.mkdir()
    _set_repo_root(monkeypatch, repos)
    _set_proj_root(monkeypatch, cc)
    _write_settings(fake_home, str(repos))
    monkeypatch.chdir(proj)

    assert ccd.main(["mytag"]) == 0
    hints = _hint_lines(capsys.readouterr().err)
    assert len(hints) == 1
    assert str(cc.resolve()) in hints[0]


@pytest.mark.parametrize("settings_text", [None, "{not json", "[]"])
def test_ccd_does_not_hint_when_settings_is_missing_or_unreadable(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys, settings_text
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    if settings_text is not None:
        (fake_home / ".claude" / "settings.json").write_text(settings_text)
    monkeypatch.chdir(proj)

    assert ccd.main(["mytag"]) == 0
    assert _hint_lines(capsys.readouterr().err) == []


def test_ccd_launches_without_a_hint_when_settings_path_is_a_directory(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    (fake_home / ".claude" / "settings.json").mkdir()
    monkeypatch.chdir(proj)

    assert ccd.main(["mytag"]) == 0
    assert "cmd" in captured_launch
    assert _hint_lines(capsys.readouterr().err) == []


def test_ccd_does_not_hint_when_no_roots_are_configured(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", raising=False)
    _write_settings(fake_home)
    proj = tmp_path / "myproj"
    proj.mkdir()
    monkeypatch.chdir(proj)

    assert ccd.main(["--force", "mytag"]) == 0
    assert _hint_lines(capsys.readouterr().err) == []


def test_ccd_dry_run_prints_no_hint(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    _write_settings(fake_home)
    monkeypatch.chdir(proj)

    assert ccd.main(["--dry-run", "mytag"]) == 0
    assert _hint_lines(capsys.readouterr().err) == []
    assert "cmd" not in captured_launch


def test_ccd_hint_is_not_printed_when_validation_fails(
    fake_home, tmp_path, monkeypatch, captured_launch, capsys
):
    repos = tmp_path / "repos"
    repos.mkdir()
    _set_repo_root(monkeypatch, repos)
    _write_settings(fake_home)
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)

    assert ccd.main(["mytag"]) == 1
    assert _hint_lines(capsys.readouterr().err) == []
    assert "cmd" not in captured_launch



def test_session_name_taken_needs_a_folder_and_user_messages(fake_home, tmp_path):
    from cc_session_tools.lib.sessions import session_name_taken

    proj = tmp_path / "repos" / "myproj"
    name = "20261222-mytag"
    assert not session_name_taken(proj, name)  # no folder
    (proj / "cc-sessions" / name).mkdir(parents=True)
    assert not session_name_taken(proj, name)  # folder, no transcript
    _write_transcript(proj, name, user_typed=False)
    assert not session_name_taken(proj, name)  # hook output only
    _write_transcript(proj, name, user_typed=True)
    assert session_name_taken(proj, name)


def test_ccd_uses_the_given_clock_for_the_date_prefix(
    fake_home, tmp_path, monkeypatch, captured_launch
):
    repos = tmp_path / "repos"
    proj = repos / "myproj"
    proj.mkdir(parents=True)
    _set_repo_root(monkeypatch, repos)
    monkeypatch.chdir(proj)

    assert ccd.main(["mytag"], now=datetime(2020, 1, 2, 23, 59, 59)) == 0
    assert (proj / "cc-sessions" / "20200102-mytag").is_dir()
    assert "20200102-mytag" in captured_launch["cmd"]
