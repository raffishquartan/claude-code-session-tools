"""ccp / ccst orch: project choice, prompt file, init, tag, launch, dry run, status.

Nothing here launches claude, touches the real ~/.claude or reads the real sessions database.
"""

from __future__ import annotations

import io as stdio
import json
import os
import signal
import stat
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pytest

from cc_session_tools.cli import ccd, ccp
from cc_session_tools.lib import orch, orch_run, sessions_db
from cc_session_tools.lib.refs import Ref
from cc_session_tools.lib.sessions import transcript_dir_for_project

NOW = datetime(2026, 12, 22, 10, 30)
TODAY = "20261222"


@pytest.fixture(autouse=True)
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    monkeypatch.delenv("CLD_SESSION_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", raising=False)
    root = tmp_path / "cc"
    root.mkdir()
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(root))
    # No test may exec the real claude.
    monkeypatch.setattr(ccd, "launch_claude", lambda cmd, env: None)
    return root


@dataclass
class Fake:
    stdin_tty: bool = True
    stdout_tty: bool = True
    stderr_tty: bool = True
    answers: list[object] = field(default_factory=list)
    claude: bool = True
    launched: list[tuple[Path, str, str, datetime]] = field(default_factory=list)
    launch_code: int = 0
    out: stdio.StringIO = field(default_factory=stdio.StringIO)
    err: stdio.StringIO = field(default_factory=stdio.StringIO)
    reads: int = 0

    def read_line(self) -> str:
        self.reads += 1
        if not self.answers:
            raise EOFError
        item = self.answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return str(item)

    def launch(self, project_dir: Path, tag: str, message: str, now: datetime) -> int:
        self.launched.append((project_dir, tag, message, now))
        return self.launch_code

    def io(self) -> orch.IO:
        return orch.IO(
            stdin_tty=self.stdin_tty,
            stdout_tty=self.stdout_tty,
            stderr_tty=self.stderr_tty,
            read_line=self.read_line,
            out=self.out,
            err=self.err,
            which=lambda name: "/usr/bin/claude" if self.claude else None,
            now=lambda: NOW,
            launch=self.launch,
        )


def run(fake: Fake, *argv: str, prog: str = "ccp") -> int:
    return orch.cli(list(argv), prog=prog, io=fake.io())


def make_project(root: Path, name: str, *, prompt: str | None = "# profile\nReading list: x\n") -> Path:
    project = root / name
    project.mkdir()
    if prompt is not None:
        (project / "prompts").mkdir()
        (project / "prompts" / "orchestration.md").write_text(prompt)
    return project


def write_transcript(project: Path, basename: str, *, user_typed: bool) -> None:
    folder = transcript_dir_for_project(project)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"uuid-{basename}"
    sessions_db.write_tag(stem, basename)  # the full name: same-tag sessions of other days must not share a transcript
    if user_typed:
        record = {"type": "user", "message": {"content": "do the thing"}}
    else:
        record = {"type": "user", "isMeta": True, "message": {"content": "<command-name>SessionStart</command-name>"}}
    (folder / f"{stem}.jsonl").write_text(json.dumps(record) + "\n")


def make_session(project: Path, basename: str, *, user_typed: bool) -> None:
    (project / "cc-sessions" / basename).mkdir(parents=True)
    write_transcript(project, basename, user_typed=user_typed)


# ---------- project list and names ----------


def test_list_projects_keeps_only_plain_project_directories(env: Path, tmp_path: Path) -> None:
    make_project(env, "project-alpha")
    make_project(env, "project-bravo")
    make_project(env, "Bad_Name")
    (env / ".hidden").mkdir()
    (env / "afile").write_text("x")
    elsewhere = tmp_path / "elsewhere" / "project-charlie"
    elsewhere.mkdir(parents=True)
    (env / "project-charlie").symlink_to(elsewhere)
    (env / "project-delta").symlink_to(env / "project-bravo")
    assert orch.list_projects(env) == [Ref("project", "project-alpha"), Ref("project", "project-bravo")]


def test_explain_unlisted_names_where_a_link_goes(env: Path, tmp_path: Path) -> None:
    make_project(env, "project-bravo")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (env / "project-charlie").symlink_to(elsewhere)
    (env / "project-delta").symlink_to(env / "project-bravo")
    assert "outside the projects root" in (orch.explain_unlisted(env, "project-charlie") or "")
    assert "project project-bravo" in (orch.explain_unlisted(env, "project-delta") or "")
    assert orch.explain_unlisted(env, "project-bravo") is None
    assert orch.explain_unlisted(env, "missing") is None


def test_suggest_close_and_lowercase_names() -> None:
    listed = [Ref("project", name) for name in ("project-alpha", "project-bravo", "other")]
    assert orch.suggest("project-alpa", listed) == orch.suggest("Project-Alpha", listed) == [Ref("project", "project-alpha")]
    assert orch.suggest("zzzzzzzz", listed) == []


@pytest.mark.parametrize("verb", ["start", "init", "status", "run", "stop"])
@pytest.mark.parametrize("arg", ["project-a", "project-alpha", "project-alpha/"])
def test_a_name_without_its_kind_is_refused_and_no_list_is_offered(env: Path, verb: str, arg: str) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    fake = Fake(answers=["1"])
    assert run(fake, verb, arg) == 2
    assert fake.reads == 0 and fake.launched == [] and list(project.iterdir()) == []


def test_a_path_in_the_project_names_it(env: Path) -> None:
    project = make_project(env, "project-alpha")
    fake = Fake()
    assert run(fake, str(project / "prompts")) == 0
    assert fake.launched[0][0].name == "project-alpha"


@pytest.mark.parametrize("arg", ["x; touch f", "$(id)", "../project-bravo", "project-alpha//", "/abs/path"])
def test_injection_samples_start_nothing(env: Path, arg: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_a: object, **_k: object) -> None:
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(os, "system", forbidden)
    monkeypatch.setattr(os, "execvpe", forbidden)
    make_project(env, "project-alpha")
    fake = Fake(stdin_tty=False)
    assert run(fake, arg) == 2
    assert "no project and no repo" in fake.err.getvalue().lower()
    assert fake.launched == []


def test_named_symlink_out_of_root_says_where_it_goes(env: Path, tmp_path: Path) -> None:
    make_project(env, "project-alpha")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (env / "project-charlie").symlink_to(elsewhere)
    fake = Fake(stdin_tty=False)
    assert run(fake, "project:project-charlie") == 2
    assert "outside the projects root" in fake.err.getvalue()


def test_named_symlink_to_another_project_says_which(env: Path) -> None:
    make_project(env, "project-bravo")
    (env / "project-delta").symlink_to(env / "project-bravo")
    fake = Fake(stdin_tty=False)
    assert run(fake, "project:project-delta") == 2
    assert "resolves to project project-bravo" in fake.err.getvalue()


# ---------- chooser ----------


def test_chooser_picks_by_number(env: Path) -> None:
    make_project(env, "project-alpha")
    make_project(env, "project-bravo")
    fake = Fake(answers=["2"])
    assert run(fake) == 0
    assert [t for _, t, _, _ in fake.launched] == ["project-bravo-orchestration"]
    assert "1) project:project-alpha" in fake.err.getvalue()


def test_bad_name_complains_suggests_and_lists(env: Path) -> None:
    make_project(env, "project-alpha")
    make_project(env, "project-bravo")
    fake = Fake(answers=["project:project-alpha"])
    assert run(fake, "project:project-alpa") == 0
    err = fake.err.getvalue()
    assert "project:project-alpa is not a project" in err
    assert "did you mean: project:project-alpha" in err
    assert "2) project:project-bravo" in err
    assert fake.launched[0][0] == env / "project-alpha"


def test_chooser_accepts_a_name_as_listed(env: Path) -> None:
    make_project(env, "project-alpha")
    make_project(env, "project-bravo")
    assert run(fake := Fake(answers=["project:project-bravo"])) == 0
    assert fake.launched[0][0].name == "project-bravo"


def test_chooser_takes_no_prefix_and_no_bare_name_and_asks_again(env: Path) -> None:
    make_project(env, "project-alpha")
    make_project(env, "project-bravo")
    fake = Fake(answers=["project:project-a", "project-bravo", "1"])
    assert run(fake) == 0
    assert "'project:project-a' is not a project" in fake.err.getvalue() and "'project-bravo' is not a project" in fake.err.getvalue()
    assert fake.launched[0][0].name == "project-alpha"


def test_chooser_lists_and_picks_beyond_ten_projects(env: Path) -> None:
    for i in range(12):
        make_project(env, f"project-{i:02d}")
    fake = Fake(answers=["12"])
    assert run(fake) == 0
    assert "12) project:project-11" in fake.err.getvalue()
    assert fake.launched[0][0].name == "project-11"


@pytest.mark.parametrize("answer", ["", "q", "Q"])
def test_chooser_cancel_exits_zero_and_starts_nothing(env: Path, answer: str) -> None:
    make_project(env, "project-alpha")
    fake = Fake(answers=[answer])
    assert run(fake) == 0
    assert fake.launched == []
    assert "cancelled" in fake.err.getvalue()


def test_chooser_end_of_input_cancels(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake(answers=[])
    assert run(fake) == 0
    assert fake.launched == []


def test_chooser_gives_up_after_three_bad_answers(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake(answers=["9", "zzz", "$(id)", "1"])
    assert run(fake) == 2
    assert "no valid answer" in fake.err.getvalue()
    assert fake.launched == []
    assert fake.answers == ["1"]


def test_ctrl_c_at_the_chooser_exits_130_without_traceback(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake(answers=[KeyboardInterrupt()])
    assert run(fake) == 130
    assert "Traceback" not in fake.err.getvalue()
    assert fake.launched == []


def test_no_terminal_prints_the_list_and_never_reads_stdin(env: Path) -> None:
    make_project(env, "project-alpha")
    make_project(env, "project-bravo")
    fake = Fake(stdin_tty=False, answers=["1"])
    assert run(fake) == 2
    assert fake.reads == 0
    assert "pick a project by name" in fake.err.getvalue()
    assert "2) project:project-bravo" in fake.err.getvalue()
    assert fake.launched == []


def test_redirected_stderr_is_not_offered_the_chooser(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake(stderr_tty=False, answers=["1"])
    assert run(fake) == 2
    assert fake.reads == 0
    assert fake.launched == []


def test_no_projects_exits_one(env: Path) -> None:
    fake = Fake()
    assert run(fake) == 1
    assert "has no projects" in fake.err.getvalue()


def test_roots_not_configured_exits_one(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT")
    fake = Fake()
    assert run(fake, "project:project-alpha") == 1
    assert "[CST-ROOTS-CONFIG-ERROR]" in fake.err.getvalue()


# ---------- prompt file ----------


def test_prompt_state_present_missing_and_limits(env: Path, tmp_path: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    assert orch.prompt_state(project).kind == "missing"
    path = orch.prompt_path(project)
    path.parent.mkdir()
    path.write_bytes(b"a" * orch.MAX_PROMPT_BYTES)
    assert orch.prompt_state(project).kind == "present"
    path.write_bytes(b"a" * (orch.MAX_PROMPT_BYTES + 1))
    state = orch.prompt_state(project)
    assert state.kind == "invalid"
    assert "is larger than 65536 bytes (65537)" in state.detail


@pytest.mark.parametrize("content", [b"", b"  \n\t\n"])
def test_prompt_state_empty_or_whitespace(env: Path, content: bytes) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "prompts").mkdir()
    orch.prompt_path(project).write_bytes(content)
    state = orch.prompt_state(project)
    assert state.kind == "invalid"
    assert "is empty" in state.detail


def test_prompt_state_directory_and_broken_symlink(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "prompts" / "orchestration.md").mkdir(parents=True)
    assert "is not a regular file" in orch.prompt_state(project).detail
    other = make_project(env, "project-bravo", prompt=None)
    (other / "prompts").mkdir()
    orch.prompt_path(other).symlink_to(other / "nowhere")
    assert "is not a regular file" in orch.prompt_state(other).detail


def test_prompt_state_prompts_is_a_file(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "prompts").write_text("x")
    state = orch.prompt_state(project)
    assert state.kind == "invalid"
    assert "is not a directory" in state.detail


def test_prompt_symlink_to_a_readable_file_outside_is_accepted(env: Path, tmp_path: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    shared = tmp_path / "shared.md"
    shared.write_text("shared profile")
    (project / "prompts").mkdir()
    orch.prompt_path(project).symlink_to(shared)
    assert orch.prompt_state(project).kind == "present"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_prompt_state_unreadable(env: Path) -> None:
    project = make_project(env, "project-alpha")
    path = orch.prompt_path(project)
    path.chmod(0)
    try:
        state = orch.prompt_state(project)
    finally:
        path.chmod(0o644)
    assert state.kind == "invalid"
    assert "cannot be read" in state.detail
    assert "chmod" in state.detail


@pytest.mark.parametrize(
    ("setup", "fragment"),
    [
        (lambda p: orch.prompt_path(p).write_bytes(b"a" * 65537), "is larger than"),
        (lambda p: orch.prompt_path(p).write_text(""), "is empty"),
    ],
)
def test_start_refuses_an_invalid_prompt(env: Path, setup, fragment: str) -> None:  # type: ignore[no-untyped-def]
    project = make_project(env, "project-alpha")
    setup(project)
    fake = Fake()
    assert run(fake, "project:project-alpha") == 1
    assert fragment in fake.err.getvalue()
    assert fake.launched == []


# ---------- other profiles ----------


def test_find_other_profile(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    assert orch.find_other_profile(project) is None
    (project / "orchestration-profile.md").write_text("x")
    assert orch.find_other_profile(project) == "orchestration-profile.md"
    (project / "orchestration-profile.md").unlink()
    (project / "docs").mkdir()
    (project / "docs" / "profile.md").write_text("x")
    (project / "CLAUDE.md").write_text("# p\n- orchestration profile: `docs/profile.md`\n")
    assert "CLAUDE.md" in (orch.find_other_profile(project) or "")
    (project / "CLAUDE.md").write_text("orchestration profile: prompts/orchestration.md\n")
    assert orch.find_other_profile(project) is None
    (project / "CLAUDE.md").write_text("orchestration profile: ./prompts/orchestration.md\n")
    assert orch.find_other_profile(project) is None


def test_start_with_an_older_profile_creates_nothing_and_does_not_offer(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "orchestration-profile.md").write_text("x")
    fake = Fake(answers=["y"])
    assert run(fake, "project:project-alpha") == 1
    assert "already has a profile at orchestration-profile.md" in fake.err.getvalue()
    assert fake.reads == 0
    assert not (project / "prompts").exists()
    assert fake.launched == []


@pytest.mark.parametrize("extra", [[], ["--force"]])
def test_init_with_an_older_profile_creates_nothing(env: Path, extra: list[str]) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "docs").mkdir()
    (project / "docs" / "profile.md").write_text("x")
    (project / "CLAUDE.md").write_text("orchestration profile: docs/profile.md\n")
    fake = Fake()
    assert run(fake, "init", "project:project-alpha", *extra) == 1
    assert "already has a profile at" in fake.err.getvalue()
    assert not (project / "prompts").exists()


def test_force_over_an_edited_prompt_is_also_refused_when_an_older_profile_exists(env: Path) -> None:
    project = make_project(env, "project-alpha")
    (project / "orchestration-profile.md").write_text("x")
    fake = Fake()
    assert run(fake, "init", "project:project-alpha", "--force") == 1
    assert orch.prompt_path(project).read_text() == "# profile\nReading list: x\n"


# ---------- missing prompt ----------


@pytest.mark.parametrize("untouched_default", [False, True])
def test_a_project_without_a_prompt_of_its_own_starts_with_a_review_and_writes_nothing(env: Path, untouched_default: bool) -> None:
    project = make_project(env, "project-alpha", prompt=orch.default_prompt_text(Ref("project", "project-alpha")) if untouched_default else None)
    before = sorted(project.rglob("*"))
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    ((_dir, tag, message, _now),) = fake.launched
    assert tag == "project-alpha-orchestration" and message == orch.FIRST_RUN_MESSAGE and "first-orchestration.md" in message
    assert fake.reads == 0 and sorted(project.rglob("*")) == before
    assert "first orchestration" in fake.err.getvalue()


def test_a_project_with_a_prompt_starts_with_it(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    assert fake.launched[0][2] == orch.FIRST_MESSAGE and "draft" not in fake.err.getvalue()


def test_an_untouched_default_beside_an_older_profile_leaves_the_choice_to_the_skill(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=orch.default_prompt_text(Ref("project", "project-alpha")))
    (project / "orchestration-profile.md").write_text("x")
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    assert fake.launched[0][2] == orch.FIRST_MESSAGE and "first orchestration" not in fake.err.getvalue()


def test_a_default_written_before_names_had_a_kind_is_untouched(env: Path) -> None:
    default = orch.default_prompt_text(Ref("project", "project-alpha"))
    earlier = default.replace("`ccp project:project-alpha`", "`ccp project-alpha`")
    assert earlier != default
    project = make_project(env, "project-alpha", prompt=earlier)
    assert not orch.has_own_prompt(project)
    orch.prompt_path(project).write_text(earlier + "one line more\n", encoding="utf-8")
    assert orch.has_own_prompt(project)


def test_a_default_with_windows_line_ends_is_untouched(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt="x")
    orch.prompt_path(project).write_bytes(orch.default_prompt_text(Ref("project", "project-alpha")).replace("\n", "\r\n").encode())
    assert orch.is_first_run(project)


@pytest.mark.parametrize("prompt", [None, "# profile\nReading list: x\n"])
def test_a_draft_is_named_to_the_user_and_to_the_session(env: Path, prompt: str | None) -> None:
    project = make_project(env, "project-alpha", prompt=prompt)
    (project / "prompts").mkdir(exist_ok=True)
    (project / "prompts" / "orchestration.draft.md").write_text("x")
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    message = fake.launched[0][2]
    assert message.startswith(orch.FIRST_RUN_MESSAGE if prompt is None else orch.FIRST_MESSAGE) and message.endswith(orch.DRAFT_MESSAGE)
    assert "prompts/orchestration.draft.md" in fake.err.getvalue()


def test_the_first_messages_name_files_that_the_skill_has() -> None:
    assert orch.skill_reference("first-orchestration.md").is_file()
    assert "first-orchestration.md" in orch.FIRST_RUN_MESSAGE and "first-orchestration.md" in orch.DRAFT_MESSAGE
    assert not any(char in orch.FIRST_RUN_MESSAGE + orch.DRAFT_MESSAGE for char in "\n`$")


# ---------- init ----------


def test_init_first_write_substitutes_only_the_project_name(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    fake = Fake()
    assert run(fake, "init", "project:project-alpha") == 0
    written = orch.prompt_path(project).read_text()
    assert written == orch.default_prompt_text(Ref("project", "project-alpha"))
    assert "<project>" not in written
    assert written.count("project-alpha") >= 2


def test_default_text_with_braces_and_percent_is_untouched(env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    skills = tmp_path / "skills"
    ref = skills / "pm-do-project-weekly-orchestration" / "references"
    ref.mkdir(parents=True)
    (ref / "default-prompt.md").write_text("# <project> {x} 100% {0} %s\n")
    monkeypatch.setattr(orch, "_skills_dir", lambda: skills)
    assert orch.default_prompt_text(Ref("project", "project-alpha")) == "# project-alpha {x} 100% {0} %s\n"


def test_init_rerun_over_an_edited_file_leaves_it(env: Path) -> None:
    project = make_project(env, "project-alpha")
    before = orch.prompt_path(project).read_bytes()
    fake = Fake()
    assert run(fake, "init", "project:project-alpha") == 0
    assert orch.prompt_path(project).read_bytes() == before
    assert "left as is" in fake.out.getvalue()
    assert list((project / "prompts").iterdir()) == [orch.prompt_path(project)]


def test_init_rerun_over_the_default_says_unchanged(env: Path) -> None:
    make_project(env, "project-alpha", prompt=None)
    assert run(Fake(), "init", "project:project-alpha") == 0
    fake = Fake()
    assert run(fake, "init", "project:project-alpha") == 0
    assert "unchanged" in fake.out.getvalue()


def test_init_force_saves_the_old_file_first(env: Path) -> None:
    project = make_project(env, "project-alpha")
    fake = Fake()
    assert run(fake, "init", "project:project-alpha", "--force") == 0
    assert orch.prompt_path(project).read_text() == orch.default_prompt_text(Ref("project", "project-alpha"))
    backup = project / "prompts" / "orchestration.md.2026.12.22-1030.bak"
    assert backup.read_text() == "# profile\nReading list: x\n"


def test_init_force_twice_in_a_minute_keeps_both_backups(env: Path) -> None:
    project = make_project(env, "project-alpha")
    run(Fake(), "init", "project:project-alpha", "--force")
    orch.prompt_path(project).write_text("second edit")
    run(Fake(), "init", "project:project-alpha", "--force")
    backups = sorted(p.name for p in (project / "prompts").glob("*.bak"))
    assert backups == [
        "orchestration.md.2026.12.22-1030-2.bak",
        "orchestration.md.2026.12.22-1030.bak",
    ]
    assert (project / "prompts" / backups[0]).read_text() == "second edit"


def test_init_exclusive_create_does_not_overwrite_a_file_that_appears(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "prompts").mkdir()
    target = orch.prompt_path(project)
    real = orch.os.path.lexists
    calls = {"n": 0}

    def late(path: object) -> bool:
        if Path(str(path)) == target and calls["n"] == 0:
            calls["n"] += 1
            target.write_text("racer")
            return False
        return real(path)  # type: ignore[arg-type]

    monkeypatch.setattr(orch.os.path, "lexists", late)
    with pytest.raises(FileExistsError):
        orch.init_prompt(project, force=False, now=NOW, prog="ccp")
    assert target.read_text() == "racer"


def test_init_refuses_a_symlinked_prompts_folder(env: Path, tmp_path: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (project / "prompts").symlink_to(elsewhere)
    fake = Fake()
    assert run(fake, "init", "project:project-alpha") == 1
    assert "refusing to write through a symlink" in fake.err.getvalue()
    assert list(elsewhere.iterdir()) == []


def test_init_force_refuses_a_symlinked_target(env: Path, tmp_path: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    shared = tmp_path / "shared.md"
    shared.write_text("shared")
    (project / "prompts").mkdir()
    orch.prompt_path(project).symlink_to(shared)
    fake = Fake()
    assert run(fake, "init", "project:project-alpha", "--force") == 1
    assert "refusing to write through a symlink" in fake.err.getvalue()
    assert shared.read_text() == "shared"


def test_init_prompts_that_is_a_file_is_refused(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "prompts").write_text("x")
    fake = Fake()
    assert run(fake, "init", "project:project-alpha") == 1
    assert "is not a directory" in fake.err.getvalue()


@pytest.mark.parametrize("tty", [True, False])
def test_init_without_a_project_is_a_usage_error(env: Path, tty: bool) -> None:
    make_project(env, "project-alpha")
    fake = Fake(stdin_tty=tty, stderr_tty=tty, answers=["1"])
    assert run(fake, "init") == 2
    assert "init needs a project name" in fake.err.getvalue()
    assert fake.reads == 0


@pytest.mark.parametrize("tty", [True, False])
def test_init_with_an_unknown_project_lists_and_exits_two(env: Path, tty: bool) -> None:
    make_project(env, "project-alpha")
    fake = Fake(stdin_tty=tty, stderr_tty=tty, answers=["1"])
    assert run(fake, "init", "project:project-zzz") == 2
    err = fake.err.getvalue()
    assert "is not a project" in err and "1) project:project-alpha" in err
    assert fake.reads == 0
    assert not (env / "project-zzz").exists()


def test_init_takes_no_part_of_a_name(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    fake = Fake()
    assert run(fake, "init", "project:project-a") == 2
    assert not (project / "prompts").exists()


# ---------- tag, message, launch ----------


def test_start_launches_in_the_project_with_the_tag_and_message(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    [(directory, tag, message, now)] = fake.launched
    assert directory == env / "project-alpha"
    assert tag == "project-alpha-orchestration"
    assert "orchestrat" in tag
    assert message == orch.FIRST_MESSAGE
    assert "prompts/orchestration.md" in message
    assert "pm-do-project-weekly-orchestration" in message
    assert now == NOW


def test_first_message_is_a_constant_with_no_interpolation() -> None:
    assert orch.FIRST_MESSAGE == (
        "Read prompts/orchestration.md (this project's orchestration prompt), then run the "
        "pm-do-project-weekly-orchestration skill (/pm-do-project-weekly-orchestration) for this project."
    )


def test_a_project_named_like_a_verb_needs_no_start(env: Path) -> None:
    make_project(env, "status")
    fake = Fake()
    assert run(fake, "project:status") == 0
    assert fake.launched[0][0].name == "status"
    fake = Fake()
    assert run(fake, "status") == 0
    assert "projects root:" in fake.out.getvalue()
    assert fake.launched == []


def test_same_day_collision_numbers_the_tag(env: Path) -> None:
    project = make_project(env, "project-alpha")
    make_session(project, f"{TODAY}-project-alpha-orchestration", user_typed=True)
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    assert fake.launched[0][1] == "project-alpha-orchestration-2"
    assert "ccr project-alpha-orchestration" in fake.err.getvalue()
    make_session(project, f"{TODAY}-project-alpha-orchestration-2", user_typed=True)
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    assert fake.launched[0][1] == "project-alpha-orchestration-3"


def test_empty_leftover_folder_is_reused(env: Path) -> None:
    project = make_project(env, "project-alpha")
    make_session(project, f"{TODAY}-project-alpha-orchestration", user_typed=False)
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    assert fake.launched[0][1] == "project-alpha-orchestration"


def test_another_day_does_not_collide(env: Path) -> None:
    project = make_project(env, "project-alpha")
    make_session(project, "20261221-project-alpha-orchestration", user_typed=True)
    fake = Fake()
    assert run(fake, "project:project-alpha") == 0
    assert fake.launched[0][1] == "project-alpha-orchestration"


def test_no_free_tag_after_twenty(env: Path) -> None:
    project = make_project(env, "project-alpha")
    for n in range(1, 21):
        suffix = "" if n == 1 else f"-{n}"
        make_session(project, f"{TODAY}-project-alpha-orchestration{suffix}", user_typed=True)
    fake = Fake()
    assert run(fake, "project:project-alpha") == 1
    assert "no free tag" in fake.err.getvalue()
    assert fake.launched == []


def test_tag_refused_by_the_session_rules_is_reported_up_front(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_project(env, "project-alpha", prompt=None)
    monkeypatch.setattr(orch.rules, "check_session_init", lambda cwd, tag, force=False: (False, ["bad tag"]))
    fake = Fake(answers=["y"])
    assert run(fake, "project:project-alpha") == 1
    assert "tag check failed" in fake.err.getvalue()
    assert "bad tag" in fake.err.getvalue()
    assert fake.reads == 0
    assert not (env / "project-alpha" / "prompts").exists()


def test_tag_passes_the_real_session_rules(env: Path) -> None:
    project = make_project(env, "photo-archive")
    assert orch.pick_tag(project, NOW, "ccp") == "photo-archive-orchestration"


def test_claude_missing_exits_one_before_launch(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake(claude=False)
    assert run(fake, "project:project-alpha") == 1
    assert "claude is not on PATH" in fake.err.getvalue()
    assert fake.launched == []


@pytest.mark.parametrize(("stdin_tty", "stdout_tty"), [(False, True), (True, False), (False, False)])
def test_real_start_needs_a_terminal(env: Path, stdin_tty: bool, stdout_tty: bool) -> None:
    make_project(env, "project-alpha")
    fake = Fake(stdin_tty=stdin_tty, stdout_tty=stdout_tty)
    assert run(fake, "project:project-alpha") == 1
    assert "needs a terminal" in fake.err.getvalue()
    assert fake.launched == []


def test_a_launch_failure_exit_code_is_passed_through(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake(launch_code=1)
    assert run(fake, "project:project-alpha") == 1


# ---------- default launcher ----------


def test_default_launcher_changes_directory_and_runs_ccd(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = make_project(env, "project-alpha")
    monkeypatch.chdir(env)
    seen: dict[str, object] = {}

    def fake_launch(cmd: list[str], environment: dict[str, str]) -> None:
        seen["cmd"] = cmd
        seen["cwd"] = Path.cwd()
        seen["env"] = environment

    monkeypatch.setattr(ccd, "launch_claude", fake_launch)
    assert ccp.launch_via_ccd(project, "project-alpha-orchestration", orch.FIRST_MESSAGE, NOW) == 0
    cmd = seen["cmd"]
    assert isinstance(cmd, list)
    assert cmd[0] == "claude"
    assert f"{TODAY}-project-alpha-orchestration" in cmd
    assert cmd[-1] == orch.FIRST_MESSAGE
    assert seen["cwd"] == project.resolve()
    assert (project / "cc-sessions" / f"{TODAY}-project-alpha-orchestration" / "out").is_dir()
    assert seen["env"]["CLD_SESSION_TAG"] == "project-alpha-orchestration"  # type: ignore[index]


def test_ccd_refusal_is_passed_through(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = make_project(env, "project-alpha")
    monkeypatch.chdir(env)
    make_session(project, f"{TODAY}-project-alpha-orchestration", user_typed=True)
    assert ccp.launch_via_ccd(project, "project-alpha-orchestration", "m", NOW) == 1


# ---------- dry run ----------


def test_dry_run_prints_the_launch_and_creates_nothing(env: Path) -> None:
    project = make_project(env, "project-alpha")
    fake = Fake(stdout_tty=False, stdin_tty=False)
    assert run(fake, "--dry-run", "project:project-alpha") == 0
    out = fake.out.getvalue()
    assert "project: project:project-alpha" in out
    assert "tag: project-alpha-orchestration" in out
    assert f"session_dir: {project / 'cc-sessions' / (TODAY + '-project-alpha-orchestration')}" in out
    assert "launch_command: ccd project-alpha-orchestration" in out
    assert fake.launched == []
    assert not (project / "cc-sessions").exists()


@pytest.mark.parametrize(
    ("prepare", "fragment", "claude"),
    [
        (lambda p: orch.prompt_path(p).write_text(""), "is empty", True),
        (lambda p: None, "claude is not on PATH", False),
    ],
)
def test_dry_run_fails_where_a_start_would(env: Path, prepare, fragment: str, claude: bool) -> None:  # type: ignore[no-untyped-def]
    project = make_project(env, "project-alpha")
    prepare(project)
    fake = Fake(answers=["y"], claude=claude)
    assert run(fake, "--dry-run", "project:project-alpha") == 1
    assert fragment in fake.err.getvalue()
    assert fake.reads == 0


def test_dry_run_of_a_first_orchestration(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    fake = Fake(stdin_tty=False, stdout_tty=False)
    assert run(fake, "--dry-run", "project:project-alpha") == 0
    assert "prompt: prompts/orchestration.md (missing)" in fake.out.getvalue() and "first-orchestration.md" in fake.out.getvalue()
    assert fake.launched == [] and not (project / "prompts").exists()


def test_an_untouched_default_is_not_shown_as_a_prompt(env: Path) -> None:
    make_project(env, "project-alpha", prompt=orch.default_prompt_text(Ref("project", "project-alpha")))
    fake = Fake()
    assert run(fake, "--dry-run", "project:project-alpha") == 0 and run(fake, "status") == 0
    assert "prompt: prompts/orchestration.md (default)" in fake.out.getvalue()
    assert fake.out.getvalue().splitlines()[-1].endswith("default, not filled in")


def test_status_names_a_draft(env: Path) -> None:
    for name, prompt in (("project-alpha", None), ("project-bravo", "x")):
        project = make_project(env, name, prompt=prompt)
        (project / "prompts").mkdir(exist_ok=True)
        (project / "prompts" / "orchestration.draft.md").write_text("x")
    fake = Fake()
    assert run(fake, "status") == 0
    lines = fake.out.getvalue().splitlines()
    assert lines[-2].endswith("missing, a draft waits for review") and lines[-1].endswith("present, a draft waits for review")


def test_dry_run_runs_the_tag_check(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_project(env, "project-alpha")
    monkeypatch.setattr(orch.rules, "check_session_init", lambda cwd, tag, force=False: (False, ["nope"]))
    fake = Fake()
    assert run(fake, "--dry-run", "project:project-alpha") == 1
    assert "tag check failed" in fake.err.getvalue()


def test_dry_run_reports_a_numbered_tag(env: Path) -> None:
    project = make_project(env, "project-alpha")
    make_session(project, f"{TODAY}-project-alpha-orchestration", user_typed=True)
    fake = Fake()
    assert run(fake, "--dry-run", "project:project-alpha") == 0
    assert "tag: project-alpha-orchestration-2" in fake.out.getvalue()


# ---------- status ----------


def test_status_table(env: Path) -> None:
    alpha = make_project(env, "project-alpha")
    make_project(env, "project-bravo", prompt=None)
    charlie = make_project(env, "project-charlie", prompt=None)
    (charlie / "orchestration-profile.md").write_text("x")
    make_project(env, "project-delta", prompt="")
    make_session(alpha, "20261208-project-alpha-orchestration", user_typed=True)
    make_session(alpha, "20261215-project-alpha-orchestration", user_typed=True)
    make_session(alpha, "20261201-project-alpha-notes", user_typed=True)
    fake = Fake()
    assert run(fake, "status") == 0
    out = fake.out.getvalue()
    assert out.startswith(f"projects root: {env}")
    rows = {line.split()[0]: line for line in out.splitlines()[2:]}
    assert rows["project:project-alpha"].split()[1:] == ["20261215-project-alpha-orchestration", "present"]
    assert rows["project:project-bravo"].split()[1:] == ["-", "missing"]
    assert "missing (profile at orchestration-profile.md)" in rows["project:project-charlie"]
    assert "invalid:" in rows["project:project-delta"]


def test_status_skips_a_just_created_scaffold_and_the_own_session(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    alpha = make_project(env, "project-alpha")
    make_session(alpha, "20261215-project-alpha-orchestration", user_typed=True)
    make_session(alpha, "20261222-project-alpha-orchestration", user_typed=False)
    fake = Fake()
    assert run(fake, "status") == 0
    assert "20261215-project-alpha-orchestration" in fake.out.getvalue()
    make_session(alpha, "20261222-project-alpha-orchestration-2", user_typed=True)
    monkeypatch.setenv("CLD_SESSION_DIR", str(alpha / "cc-sessions" / "20261222-project-alpha-orchestration-2"))
    fake = Fake()
    assert run(fake, "status") == 0
    assert "20261215-project-alpha-orchestration" in fake.out.getvalue()
    assert "20261222" not in fake.out.getvalue()


def test_status_with_no_orchestration_folder_shows_a_dash(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake()
    assert run(fake, "status") == 0
    assert fake.out.getvalue().splitlines()[-1].split() == ["project:project-alpha", "-", "present"]


def test_status_rejects_extra_arguments(env: Path) -> None:
    make_project(env, "project-alpha")
    fake = Fake()
    assert run(fake, "status", "project:project-alpha", "project:project-bravo") == 2


def test_status_with_no_projects(env: Path) -> None:
    fake = Fake()
    assert run(fake, "status") == 0
    assert "(no projects)" in fake.out.getvalue()


def test_status_roots_error(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT")
    fake = Fake()
    assert run(fake, "status") == 1


# ---------- command line ----------


def test_version_and_help_exit_zero() -> None:
    fake = Fake()
    assert run(fake, "--version") == 0
    assert fake.out.getvalue().startswith("ccp ")
    assert run(fake, "--help") == 0
    assert "init project:NAME" in fake.out.getvalue()


def test_unknown_option_is_a_usage_error() -> None:
    assert run(Fake(), "--nope") == 2


def test_every_error_fragment_is_used_by_the_module() -> None:
    source = Path(orch.__file__).read_text() + Path(orch_run.__file__).read_text()
    for key in orch.ERROR_FRAGMENTS:
        assert f"ERROR_FRAGMENTS['{key}']" in source or f'ERROR_FRAGMENTS["{key}"]' in source or key in ("roots", "ccd_refused"), key


# ---------- code review 9 ----------


def test_init_force_over_a_directory_is_refused_not_a_traceback(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "prompts" / "orchestration.md").mkdir(parents=True)
    fake = Fake()
    assert run(fake, "init", "project:project-alpha", "--force") == 1
    assert "is not a regular file" in fake.err.getvalue()
    assert "Traceback" not in fake.err.getvalue()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_init_in_a_read_only_project_is_a_structured_error(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    project.chmod(0o555)
    try:
        fake = Fake()
        assert run(fake, "init", "project:project-alpha") == 1
    finally:
        project.chmod(0o755)
    assert "cannot write" in fake.err.getvalue()
    assert not (project / "prompts").exists()


def test_init_force_failing_to_replace_leaves_no_temp_file_and_the_original(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(env, "project-alpha")
    before = orch.prompt_path(project).read_bytes()

    def boom(src: object, dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(orch.os, "replace", boom)
    fake = Fake()
    assert run(fake, "init", "project:project-alpha", "--force") == 1
    assert "cannot write" in fake.err.getvalue()
    assert orch.prompt_path(project).read_bytes() == before
    assert [p.name for p in (project / "prompts").iterdir() if p.name.endswith(".tmp")] == []


def test_init_force_keeps_the_file_mode_on_the_new_file_and_the_backup(env: Path) -> None:
    project = make_project(env, "project-alpha")
    orch.prompt_path(project).chmod(0o600)
    old = os.umask(0o022)
    try:
        assert run(Fake(), "init", "project:project-alpha", "--force") == 0
    finally:
        os.umask(old)
    assert stat.S_IMODE(orch.prompt_path(project).stat().st_mode) == 0o600
    [backup] = list((project / "prompts").glob("*.bak"))
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "line",
    [
        "Orchestration profile: none yet",
        "orchestration profile: docs/gone.md",
        "orchestration profile:",
    ],
)
def test_a_profile_line_naming_no_existing_file_is_not_a_profile(env: Path, line: str) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "CLAUDE.md").write_text(f"# p\n{line}\n")
    assert orch.find_other_profile(project) is None
    fake = Fake()
    assert run(fake, "init", "project:project-alpha") == 0
    assert orch.prompt_path(project).exists()


def test_a_profile_line_naming_an_existing_file_is_found(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    (project / "docs").mkdir()
    (project / "docs" / "profile.md").write_text("x")
    (project / "CLAUDE.md").write_text("- orchestration profile: `docs/profile.md`\n")
    assert "docs/profile.md" in (orch.find_other_profile(project) or "")


def test_a_profile_line_naming_the_prompt_through_a_link_is_not_another_location(env: Path) -> None:
    project = make_project(env, "project-alpha")
    (project / "alias.md").symlink_to(orch.prompt_path(project))
    (project / "CLAUDE.md").write_text("orchestration profile: alias.md\n")
    assert orch.find_other_profile(project) is None


def test_a_claude_md_that_is_a_fifo_does_not_hang(env: Path) -> None:
    project = make_project(env, "project-alpha", prompt=None)
    os.mkfifo(project / "CLAUDE.md")

    def stuck(_n: int, _f: object) -> None:
        raise TimeoutError("find_other_profile blocked on a FIFO")

    signal.signal(signal.SIGALRM, stuck)
    signal.alarm(5)
    try:
        assert orch.find_other_profile(project) is None
    finally:
        signal.alarm(0)


def test_status_counts_a_used_session_whose_transcript_is_gone(env: Path) -> None:
    project = make_project(env, "project-bravo")
    (project / "cc-sessions" / "20261101-project-bravo-orchestration").mkdir(parents=True)
    fake = Fake()
    assert run(fake, "status") == 0
    assert fake.out.getvalue().splitlines()[-1].split()[1] == "20261101-project-bravo-orchestration"


def test_an_absolute_path_argument_is_never_followed(env: Path, tmp_path: Path) -> None:
    make_project(env, "project-alpha")
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "lnk"
    link.symlink_to(target)
    fake = Fake(stdin_tty=False)
    assert run(fake, str(link)) == 2
    assert "resolves" not in fake.err.getvalue()
    assert str(target) not in fake.err.getvalue()


def test_the_roots_error_carries_the_program_prefix(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT")
    fake = Fake()
    assert run(fake, "status") == 1
    assert fake.err.getvalue().startswith("ccp: ")
    fake = Fake()
    assert run(fake, "status", prog="ccst orch") == 1
    assert fake.err.getvalue().startswith("ccst orch: ")


def test_same_day_numbered_folders_sort_numerically(env: Path) -> None:
    project = make_project(env, "project-alpha")
    for n in (None, 2, 3, 9, 10, 20):
        suffix = "" if n is None else f"-{n}"
        make_session(project, f"{TODAY}-project-alpha-orchestration{suffix}", user_typed=True)
    assert orch.last_orchestration(project) == f"{TODAY}-project-alpha-orchestration-20"
    (project / "cc-sessions" / f"{TODAY}-project-alpha-orchestration-20").rename(
        project / "cc-sessions" / "gone"
    )
    assert orch.last_orchestration(project) == f"{TODAY}-project-alpha-orchestration-10"


def test_a_session_folder_with_odd_characters_is_never_listed(env: Path) -> None:
    project = make_project(env, "project-alpha")
    make_session(project, "20261215-project-alpha-orchestration", user_typed=True)
    make_session(project, "20261216-orchestrat\x1b[31mion", user_typed=True)
    assert orch.last_orchestration(project) == "20261215-project-alpha-orchestration"


def test_usage_errors_go_to_the_injected_streams(env: Path) -> None:
    fake = Fake()
    assert run(fake, "--nope") == 2
    assert "usage:" in fake.err.getvalue()
    fake = Fake()
    assert run(fake, "--version") == 0
    assert fake.out.getvalue().startswith("ccp ")
