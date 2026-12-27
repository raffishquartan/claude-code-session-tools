"""End-to-end test: invoke move_session.py as a subprocess against a synthetic
source and assert all artifacts are correct."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.rules import encode_cwd

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "move_session.py"
# Prepend the repo's src so the subprocess uses the local cc_session_tools,
# not a previously installed editable install that may lag behind.
_REPO_SRC = str(Path(__file__).resolve().parents[3] / "src")


def _run(*args, env=None):
    """Invoke the script and return (returncode, stdout, stderr)."""
    full_env = os.environ.copy()
    # Strip CLAUDECODE so the in-session detector doesn't trip in a real CC
    # context where these tests are being executed.
    full_env.pop("CLAUDECODE", None)
    full_env.pop("CLAUDE_PROJECT_DIR", None)
    # Ensure the local cc_session_tools takes precedence over any installed version.
    existing = full_env.get("PYTHONPATH", "")
    full_env["PYTHONPATH"] = _REPO_SRC + (":" + existing if existing else "")
    if env:
        full_env.update(env)
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, env=full_env,
    )
    return proc.returncode, proc.stdout, proc.stderr


class TestEndToEnd:
    def test_move_and_rename_creates_all_artifacts(
            self, tmp_home, projects_root, roots_file, make_session, tmp_path):
        """Full MOVE+RENAME: dst dir copied, dst jsonl rewritten, tombstone
        appended, cleanup script generated, no pending-rename marker."""
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"script failed: {err}\n{out}"
        assert "VERIFICATION" in out
        assert "RESULT              : PASS" in out

        # Destination cc-sessions dir exists with copied content.
        dst_dir = dst_cwd / "cc-sessions" / "20260503-renamed"
        assert dst_dir.is_dir()
        assert (dst_dir / "working" / "WORKLOG.md").read_text() == "test worklog\n"

        # Destination jsonl exists in the new project key, with paths rewritten.
        dst_key = encode_cwd(str(dst_cwd))
        dst_jsonl = tmp_home / ".claude" / "projects" / dst_key / f"{uuid}.jsonl"
        assert dst_jsonl.is_file()
        text = dst_jsonl.read_text()
        assert str(src_dir.parent.parent) not in text  # old cwd gone
        assert str(dst_cwd) in text  # new cwd present

        # The picker label lives in the transcript; no marker file is written.
        assert not (dst_dir / ".pending-rename").exists()

        # Tombstone written at source.
        assert (src_dir / "TOMBSTONE.md").is_file()

        # Cleanup script generated and points at /tmp.
        # Find the path it printed.
        cleanup_lines = [l for l in out.splitlines()
                         if "/tmp/move-session-cleanup-" in l]
        assert cleanup_lines, "cleanup script path not printed"

    def test_dry_run_writes_nothing(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, _, uuid = make_session("src-proj", "20260503-dry")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-newname",
            "--uuid", uuid,
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0
        assert "DRY-RUN" in out
        assert not (dst_cwd / "cc-sessions").exists()

    def test_refuses_to_clobber_existing_destination(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, _, uuid = make_session("src-proj", "20260503-src")
        dst_cwd = projects_root / "dst-proj"
        dst_dir = dst_cwd / "cc-sessions" / "20260503-renamed"
        dst_dir.mkdir(parents=True)  # pre-existing
        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc != 0
        assert "ABORT" in (out + err)

    def test_invalid_dst_root_rejected(
            self, tmp_home, projects_root, roots_file, make_session, tmp_path):
        src_dir, _, uuid = make_session("src-proj", "20260503-src")
        # Destination outside any registered root.
        bogus = tmp_path / "not-a-root" / "proj"
        bogus.mkdir(parents=True)
        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(bogus),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc != 0
        assert "not a direct subdirectory" in (out + err)

    def test_tag_validation_failure(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, _, uuid = make_session("src-proj", "20260503-src")
        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260504-changed-date-prefix",
            "--uuid", uuid,
            env={"HOME": str(tmp_home)},
        )
        assert rc != 0
        assert "date prefix is immutable" in (out + err)

    def test_auto_includes_memory_when_sole_session(
            self, tmp_home, projects_root, roots_file, make_session):
        """Item 3.5: source key has only one session -> memory auto-copied."""
        src_dir, _, uuid = make_session("src-proj", "20260503-only")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        # Plant a memory dir alongside the source jsonl.
        src_key_dir = (tmp_home / ".claude" / "projects" /
                       encode_cwd(str(projects_root / "src-proj")))
        (src_key_dir / "memory").mkdir()
        (src_key_dir / "memory" / "MEMORY.md").write_text("- item 1\n")

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-newname",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert "auto: source key had only this session" in out
        dst_key_dir = (tmp_home / ".claude" / "projects" /
                       encode_cwd(str(dst_cwd)))
        assert (dst_key_dir / "memory" / "MEMORY.md").is_file()

    def test_does_not_auto_include_memory_when_siblings(
            self, tmp_home, projects_root, roots_file, make_session):
        """If source key has siblings, memory belongs to the project, not the
        moving session - leave it alone."""
        src_dir, _, uuid = make_session(
            "src-proj", "20260503-one", extra_jsonls=2)
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        src_key_dir = (tmp_home / ".claude" / "projects" /
                       encode_cwd(str(projects_root / "src-proj")))
        (src_key_dir / "memory").mkdir()
        (src_key_dir / "memory" / "MEMORY.md").write_text("- shared\n")

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0
        assert "memory NOT copied" in out
        dst_key_dir = (tmp_home / ".claude" / "projects" /
                       encode_cwd(str(dst_cwd)))
        assert not (dst_key_dir / "memory").exists()

    def test_plan_shows_matched_root(
            self, tmp_home, projects_root, roots_file, make_session):
        """Item 3.7.1: plan output shows which root the dst cwd is under."""
        src_dir, _, uuid = make_session("src-proj", "20260503-x")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-y",
            "--uuid", uuid,
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0
        assert "dst cwd valid      : yes" in out
        assert str(projects_root) in out


def _picker_label_lines(tag: str, uuid: str) -> list[str]:
    """The exact pair of lines Claude Code's /rename writes, pinned byte for
    byte (compact separators, key order) because the shape is an undocumented
    Claude Code internal: a change here should be a deliberate one."""
    return [
        '{"type":"custom-title","customTitle":"%s","sessionId":"%s"}' % (tag, uuid),
        '{"type":"agent-name","agentName":"%s","sessionId":"%s"}' % (tag, uuid),
    ]


def _title_records(path: Path) -> list[dict]:
    return [
        r for r in (json.loads(l) for l in path.read_text().splitlines() if l.strip())
        if r.get("type") in ("custom-title", "agent-name")
    ]


class TestPickerLabel:
    """Tag-changing operations append a custom-title + agent-name pair to the
    transcript the session resumes into, so the picker and status line show
    the new tag on first resume. RENAME-only appends to the shared transcript
    (src_jsonl == dst_jsonl) but never tombstone records, which would corrupt
    the conversation the user resumes into."""

    def test_rename_only_appends_exactly_the_title_pair(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        before = src_jsonl.read_bytes()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        after = src_jsonl.read_bytes()
        assert after.startswith(before), "original transcript bytes must be a prefix"
        tail = after[len(before):].decode().splitlines()
        assert tail == _picker_label_lines("20260503-new-tag", uuid)
        assert "[TOMBSTONE]" not in after.decode()
        assert "jsonl tombstone records skipped (rename-only" in out
        assert "20260503-new-tag" in out and "picker label" in out
        # TOMBSTONE.md still goes into the source dir (preserved as a record).
        assert (src_dir / "TOMBSTONE.md").is_file()
        assert not (src_dir.parent / "20260503-new-tag" / ".pending-rename").exists()

    def test_move_and_rename_appends_to_destination_only(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        dst_jsonl = (tmp_home / ".claude" / "projects" /
                     encode_cwd(str(dst_cwd)) / f"{uuid}.jsonl")
        assert dst_jsonl.read_text().splitlines()[-2:] == _picker_label_lines(
            "20260503-renamed", uuid)
        assert len(_title_records(dst_jsonl)) == 2
        # The source gets only the tombstone pair.
        assert _title_records(src_jsonl) == []
        src_tail = [json.loads(l) for l in src_jsonl.read_text().splitlines()[-2:]]
        assert [r["type"] for r in src_tail] == ["user", "assistant"]
        assert "[TOMBSTONE]" in src_tail[0]["message"]["content"]

    def test_move_only_appends_no_title(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        dst_jsonl = (tmp_home / ".claude" / "projects" /
                     encode_cwd(str(dst_cwd)) / f"{uuid}.jsonl")
        assert _title_records(dst_jsonl) == []
        assert _title_records(src_jsonl) == []

    def test_transcript_without_trailing_newline(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        src_jsonl.write_bytes(src_jsonl.read_bytes().rstrip(b"\n"))
        idle = os.stat(src_jsonl).st_mtime - 120
        os.utime(src_jsonl, (idle, idle))

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        lines = src_jsonl.read_text().splitlines()
        for line in lines:
            json.loads(line)  # every line still parses
        assert len(lines) == 4
        assert lines[-2:] == _picker_label_lines("20260503-new-tag", uuid)

    def test_dry_run_leaves_transcript_untouched(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        before = src_jsonl.read_bytes()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert "DRY-RUN" in out
        assert src_jsonl.read_bytes() == before

    def test_verify_only_leaves_transcripts_untouched(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        dst_jsonl = (tmp_home / ".claude" / "projects" /
                     encode_cwd(str(dst_cwd)) / f"{uuid}.jsonl")
        src_before = src_jsonl.read_bytes()
        dst_before = dst_jsonl.read_bytes()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--verify-only",
            env={"HOME": str(tmp_home)},
        )
        # The verification verdict is not under test here, only that
        # --verify-only writes nothing.
        assert "VERIFY-ONLY" in out, f"{err}\n{out}"
        assert src_jsonl.read_bytes() == src_before
        assert dst_jsonl.read_bytes() == dst_before

    def _move(self, tmp_home, projects_root, make_session, *, tombstone: bool,
              dst_name: str = "dst-proj", src=None):
        """MOVE a session (a new one unless `src` gives (src_dir, src_jsonl,
        uuid)) into projects_root/<dst_name>; return (src_jsonl, move_args)."""
        src_dir, src_jsonl, uuid = src or make_session("src-proj", "20260503-source")
        dst_cwd = projects_root / dst_name
        dst_cwd.mkdir()
        move_args = [
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
        ]
        rc, out, err = _run(
            *move_args, "--execute",
            *([] if tombstone else ["--no-tombstone"]),
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        return src_jsonl, move_args

    def _verify_only(self, tmp_home, move_args):
        return _run(*move_args, "--verify-only", env={"HOME": str(tmp_home)})

    def test_verify_only_after_move_passes_on_the_tombstone(
            self, tmp_home, projects_root, roots_file, make_session):
        _, move_args = self._move(
            tmp_home, projects_root, make_session, tombstone=True)
        rc, out, err = self._verify_only(tmp_home, move_args)
        assert rc == 0, f"{err}\n{out}"
        assert "RESULT              : PASS" in out
        assert "tombstone lines excluded from src: 2" in out
        assert "expected" not in out
        assert "unexplained" not in out

    def test_verify_only_flags_conversation_after_the_tombstone(
            self, tmp_home, projects_root, roots_file, make_session):
        """A still-live source gained a non-tombstone line after the copy:
        the tombstone is excluded, the extra line is not."""
        src_jsonl, move_args = self._move(
            tmp_home, projects_root, make_session, tombstone=True)
        with src_jsonl.open("a") as fh:
            fh.write(json.dumps({"type": "user", "uuid": "x"}) + "\n")
        rc, out, err = self._verify_only(tmp_home, move_args)
        assert rc != 0, f"{err}\n{out}"
        assert "RESULT              : FAIL" in out
        assert "tombstone lines excluded from src: 2" in out
        assert "1 more line(s) than dst" in out
        assert "unexplained" in out

    def test_verify_only_flags_extra_source_lines_it_cannot_explain(
            self, tmp_home, projects_root, roots_file, make_session):
        src_jsonl, move_args = self._move(
            tmp_home, projects_root, make_session, tombstone=False)
        with src_jsonl.open("a") as fh:
            fh.write(json.dumps({"type": "user", "uuid": "x"}) + "\n")
        rc, out, err = self._verify_only(tmp_home, move_args)
        assert rc != 0, f"{err}\n{out}"
        assert "RESULT              : FAIL" in out
        assert "1 more line(s) than dst" in out
        assert "unexplained" in out
        assert "tombstone lines excluded" not in out

    def test_verify_only_passes_for_both_copies_of_a_source_moved_twice(
            self, tmp_home, projects_root, roots_file, make_session):
        """A to B, then A to C: the C copy already holds B's tombstone, so
        only C's is excluded for C; both are excluded for B."""
        src = make_session("src-proj", "20260503-source")
        _, args_b = self._move(tmp_home, projects_root, make_session,
                               tombstone=True, dst_name="dst-b", src=src)
        _, args_c = self._move(tmp_home, projects_root, make_session,
                               tombstone=True, dst_name="dst-c", src=src)

        rc, out, err = self._verify_only(tmp_home, args_c)
        assert rc == 0, f"{err}\n{out}"
        assert "RESULT              : PASS" in out
        assert "tombstone lines excluded from src: 2" in out

        rc, out, err = self._verify_only(tmp_home, args_b)
        assert rc == 0, f"{err}\n{out}"
        assert "RESULT              : PASS" in out
        assert "tombstone lines excluded from src: 4" in out

    def test_verify_only_prints_no_explanation_when_lengths_agree(
            self, tmp_home, projects_root, roots_file, make_session):
        _, move_args = self._move(
            tmp_home, projects_root, make_session, tombstone=False)
        rc, out, err = self._verify_only(tmp_home, move_args)
        assert rc == 0, f"{err}\n{out}"
        assert "RESULT              : PASS" in out
        assert "more line(s) than dst" not in out
        assert "tombstone lines excluded" not in out
        assert "expected" not in out and "unexplained" not in out

    def test_move_does_append_tombstone_records_to_source(
            self, tmp_home, projects_root, roots_file, make_session):
        """Counterpart: confirm that the MOVE path DOES still append records
        to the source jsonl. The fix above must not regress the move path."""
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-src")
        before_lines = sum(1 for _ in src_jsonl.open())
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert "appended 2 tombstone records" in out
        after_lines = sum(1 for _ in src_jsonl.open())
        assert after_lines == before_lines + 2


def _dead_pid() -> int:
    """A pid that belonged to a process which has already exited."""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _write_process_record(tmp_home: Path, pid: int, session_uuid: str) -> None:
    """Mimic Claude Code's live-process registry, ~/.claude/sessions/<pid>.json."""
    sessions = tmp_home / ".claude" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / f"{pid}.json").write_text(
        json.dumps({"pid": pid, "sessionId": session_uuid, "cwd": "/home/alice"}))


class TestLivenessRefusal:
    """A tag-changing operation refuses (exit 2, transcript untouched) when a
    live Claude Code process holds the session, even when the script itself
    runs from a plain shell: that process would re-append its old title after
    its next prompt and silently undo the rename."""

    def test_live_process_record_refuses_from_plain_shell(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        _write_process_record(tmp_home, os.getpid(), uuid)
        before = src_jsonl.read_bytes()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 2, f"{err}\n{out}"
        assert "REFUSED (RENAME)" in out
        assert f"pid {os.getpid()}" in out
        assert src_jsonl.read_bytes() == before
        assert not (src_dir.parent / "20260503-new-tag").exists()

    def test_dead_process_record_does_not_refuse(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        _write_process_record(tmp_home, _dead_pid(), uuid)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert src_jsonl.read_text().splitlines()[-2:] == _picker_label_lines(
            "20260503-new-tag", uuid)

    def test_live_record_for_another_session_does_not_refuse(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, _, uuid = make_session("proj", "20260503-old-tag")
        _write_process_record(tmp_home, os.getpid(), "some-other-session-uuid")

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

    def test_recently_written_transcript_refuses_from_plain_shell(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        os.utime(src_jsonl)  # written just now
        before = src_jsonl.read_bytes()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 2, f"{err}\n{out}"
        assert "actively appending" in out
        assert src_jsonl.read_bytes() == before

    def test_move_only_ignores_live_process_record(
            self, tmp_home, projects_root, roots_file, make_session):
        """A MOVE without a rename leaves the title alone, so a running
        process re-appending it is harmless; the liveness check is scoped to
        tag-changing operations."""
        src_dir, _, uuid = make_session("src-proj", "20260503-source")
        _write_process_record(tmp_home, os.getpid(), uuid)
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"


class TestInSessionRecipe:
    """The refusal recipe printed when the script runs inside the session it
    is asked to rename."""

    def test_recipe_uses_ccst_move_session_and_no_rename_step(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old-tag")
        os.utime(src_jsonl)  # the running session has just written to it
        before = src_jsonl.read_bytes()

        proc = subprocess.run(
            [sys.executable, str(SCRIPT),
             "--src-session", str(src_dir),
             "--rename-tag", "20260503-new-tag",
             "--uuid", uuid,
             "--execute"],
            capture_output=True, text=True, cwd=str(src_dir.parent.parent),
            env={**os.environ, "HOME": str(tmp_home), "CLAUDECODE": "1",
                 "PYTHONPATH": _REPO_SRC},
        )
        out = proc.stdout + proc.stderr
        assert proc.returncode == 2, out
        assert src_jsonl.read_bytes() == before
        assert "ccst move-session" in out
        assert "python3 " not in out
        assert "/rename" not in out


class TestIncludeMemoryWarnInRenameOnly:
    """Item 5.4.2: --include-memory passed to a rename-only operation should
    emit a WARNING and continue (no copy possible because project key is
    unchanged)."""

    def test_warning_printed_and_no_copy_attempted(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("proj", "20260503-old")
        # Plant a memory dir to make a copy attempt visible if it were made.
        src_key_dir = src_jsonl.parent
        (src_key_dir / "memory").mkdir()
        (src_key_dir / "memory" / "MEMORY.md").write_text("- shared\n")

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new",
            "--uuid", uuid,
            "--include-memory",
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert "WARNING: --include-memory ignored (rename-only" in out
        # Same project key - the memory dir is unchanged where it was, and
        # there is no other key to copy to. Just confirm we didn't somehow
        # create a duplicate.
        all_memory_dirs = list(
            (tmp_home / ".claude" / "projects").glob("*/memory"))
        assert len(all_memory_dirs) == 1


class TestTaskMigration:
    """Task files under ~/.claude/tasks/<src-session-key>/ are migrated to
    ~/.claude/tasks/<dst-session-key>/ on execute. The src-session-key is the
    full abs path of the source session dir with '/' replaced by '-'."""

    def _make_task_files(
        self, tmp_home: Path, session_dir: Path, *, count: int = 3
    ) -> tuple[Path, list[str]]:
        """Create `count` synthetic task JSON files in the task dir for session_dir."""
        import uuid as uuidlib
        task_key = encode_cwd(str(session_dir))
        task_dir = tmp_home / ".claude" / "tasks" / task_key
        task_dir.mkdir(parents=True)
        ids = []
        for _ in range(count):
            uid = str(uuidlib.uuid4())
            (task_dir / f"{uid}.json").write_text(json.dumps({"id": uid, "title": "test"}))
            ids.append(uid)
        return task_dir, ids

    def _dst_task_dir(self, tmp_home: Path, dst_session_dir: Path) -> Path:
        dst_task_key = encode_cwd(str(dst_session_dir))
        return tmp_home / ".claude" / "tasks" / dst_task_key

    def test_task_files_migrated_on_move(
            self, tmp_home, projects_root, roots_file, make_session):
        """MOVE: task dir is copied from src key to dst key."""
        src_dir, _, uuid = make_session("srcproj", "20260503-src")
        dst_cwd = projects_root / "dstproj"
        dst_cwd.mkdir()
        src_task_dir, task_ids = self._make_task_files(tmp_home, src_dir)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        dst_session_dir = dst_cwd / "cc-sessions" / "20260503-src"
        dst_task_dir = self._dst_task_dir(tmp_home, dst_session_dir)
        assert dst_task_dir.is_dir(), f"dst task dir not created: {dst_task_dir}"
        actual_ids = {p.stem for p in dst_task_dir.glob("*.json")}
        assert actual_ids == set(task_ids)

    def test_task_files_migrated_on_rename(
            self, tmp_home, projects_root, roots_file, make_session):
        """RENAME: task dir is copied from old-tag key to new-tag key."""
        src_dir, _, uuid = make_session("myproj", "20260503-oldtag")
        src_task_dir, task_ids = self._make_task_files(tmp_home, src_dir, count=2)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-newtag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        dst_session_dir = src_dir.parent.parent / "cc-sessions" / "20260503-newtag"
        dst_task_dir = self._dst_task_dir(tmp_home, dst_session_dir)
        assert dst_task_dir.is_dir(), f"dst task dir not created: {dst_task_dir}"
        actual_ids = {p.stem for p in dst_task_dir.glob("*.json")}
        assert actual_ids == set(task_ids)

    def test_dry_run_reports_task_count_and_paths(
            self, tmp_home, projects_root, roots_file, make_session):
        """Dry-run: count and both paths printed; nothing created on disk."""
        src_dir, _, uuid = make_session("srcproj", "20260503-src")
        dst_cwd = projects_root / "dstproj"
        dst_cwd.mkdir()
        src_task_dir, _ = self._make_task_files(tmp_home, src_dir, count=3)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0
        combined = out + err
        assert "3" in combined
        assert str(src_task_dir) in combined

        dst_session_dir = dst_cwd / "cc-sessions" / "20260503-src"
        dst_task_dir = self._dst_task_dir(tmp_home, dst_session_dir)
        assert not dst_task_dir.exists(), "dry-run must not create dst task dir"

    def test_no_task_dir_silently_skipped_on_execute(
            self, tmp_home, projects_root, roots_file, make_session):
        """If src task dir does not exist, execute succeeds with no task dir created."""
        src_dir, _, uuid = make_session("srcproj", "20260503-src")
        dst_cwd = projects_root / "dstproj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        dst_session_dir = dst_cwd / "cc-sessions" / "20260503-src"
        dst_task_dir = self._dst_task_dir(tmp_home, dst_session_dir)
        assert not dst_task_dir.exists()

    def test_task_dir_clobber_aborts_before_any_copy(
            self, tmp_home, projects_root, roots_file, make_session):
        """If dst task dir already exists, abort (consistent with clobber check)."""
        src_dir, _, uuid = make_session("srcproj", "20260503-src")
        dst_cwd = projects_root / "dstproj"
        dst_cwd.mkdir()
        self._make_task_files(tmp_home, src_dir, count=2)

        dst_session_dir = dst_cwd / "cc-sessions" / "20260503-src"
        dst_task_dir = self._dst_task_dir(tmp_home, dst_session_dir)
        dst_task_dir.mkdir(parents=True)  # pre-existing

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc != 0
        combined = out + err
        assert "ABORT" in combined
        # cc-sessions dir must NOT have been copied either - abort is pre-flight
        assert not (dst_cwd / "cc-sessions" / "20260503-src").exists()

    def test_printed_cleanup_command_runs_nothing_from_the_tag(
            self, tmp_home, projects_root, roots_file, make_session, tmp_path):
        """The printed `bash <script>` line is pasted into a shell, so it must be quoted."""
        src_dir, _, uuid = make_session("srcproj", "20260503-a$(touch injected) b")
        dst_cwd = projects_root / "dstproj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir), "--dst-cwd", str(dst_cwd), "--uuid", uuid,
            "--execute", env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        command = next(line.strip() for line in out.splitlines() if line.strip().startswith("bash "))
        subprocess.run(["bash", "-c", command], cwd=tmp_path, check=True, capture_output=True)

        assert not src_dir.exists()
        assert not (tmp_path / "injected").exists()

    def test_cleanup_script_contains_task_dir_removal(
            self, tmp_home, projects_root, roots_file, make_session, tmp_path):
        """After execute, the cleanup script includes rm -rf of the src task dir."""
        src_dir, _, uuid = make_session("srcproj", "20260503-src")
        dst_cwd = projects_root / "dstproj"
        dst_cwd.mkdir()
        src_task_dir, _ = self._make_task_files(tmp_home, src_dir, count=1)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        # Find the cleanup script path from output
        cleanup_path = None
        for line in out.splitlines():
            stripped = line.strip()
            if stripped.startswith("bash ") and "/tmp/move-session-cleanup-" in stripped:
                cleanup_path = Path(stripped.split(None, 1)[1])
                break
        assert cleanup_path and cleanup_path.is_file(), (
            f"cleanup script not found in output:\n{out}"
        )
        script_text = cleanup_path.read_text()
        assert str(src_task_dir) in script_text
        assert "rm -rf" in script_text


class TestEmptyJsonlRefusedEarly:
    """Item 5.4.3: when tombstoning is on (default), an empty/malformed source
    jsonl must be refused before any copy happens, with a clear error pointing
    at --no-tombstone or fixing the source. With --no-tombstone, the same
    source must succeed because last_record is no longer needed."""

    def _empty_session(self, tmp_home, projects_root):
        """Make a session whose jsonl exists but has zero parseable records."""
        cwd = projects_root / "empty-proj"
        cwd.mkdir(parents=True, exist_ok=True)
        session_dir = cwd / "cc-sessions" / "20260503-empty"
        (session_dir / "working").mkdir(parents=True)
        (session_dir / "out").mkdir()
        encoded = encode_cwd(str(cwd))
        key_dir = tmp_home / ".claude" / "projects" / encoded
        key_dir.mkdir(parents=True, exist_ok=True)
        import uuid as uuidlib
        uid = str(uuidlib.uuid4())
        jsonl = key_dir / f"{uid}.jsonl"
        # Truly empty: no records at all.
        jsonl.write_text("")
        return session_dir, jsonl, uid

    def test_refuses_early_with_clear_error(
            self, tmp_home, projects_root, roots_file):
        session_dir, _, uid = self._empty_session(tmp_home, projects_root)
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        rc, out, err = _run(
            "--src-session", str(session_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc != 0
        combined = out + err
        assert "no parseable records" in combined
        assert "--no-tombstone" in combined
        # Critical: refused EARLY - destination cc-sessions dir must not exist.
        assert not (dst_cwd / "cc-sessions").exists()

    def test_no_tombstone_flag_lets_empty_source_succeed(
            self, tmp_home, projects_root, roots_file):
        session_dir, _, uid = self._empty_session(tmp_home, projects_root)
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        rc, out, err = _run(
            "--src-session", str(session_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uid,
            "--no-tombstone",
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert (dst_cwd / "cc-sessions" / "20260503-empty").is_dir()


class TestTagFileDiscovery:
    """Fix A: discover_session_jsonl must resolve the correct jsonl via the
    .tag file when a RENAME has been performed but /rename hasn't run inside
    CC yet (so custom_titles still contains the old tag, not the new one).

    Scenario reproduced from the double-move investigation:
      1. Two sessions exist on the same date (date-prefix fallback ambiguous).
      2. One session is RENAME'd (writes .tag file, doesn't touch custom_titles).
      3. A MOVE of the renamed session must succeed without --uuid."""

    def test_move_after_rename_resolves_via_tag_file(
            self, tmp_home, projects_root, roots_file, make_session):
        """MOVE after RENAME (no /rename in CC): .tag file lookup resolves the
        correct jsonl even when multiple same-date sessions exist."""
        # Two sessions from the same date so date-prefix fallback is ambiguous.
        src_dir_alpha, jsonl_alpha, uuid_alpha = make_session(
            "src-proj", "20260601-alpha")
        _, jsonl_beta, _ = make_session(
            "src-proj", "20260601-beta")

        # Simulate RENAME: copy cc-sessions dir, write .tag file, leave
        # custom_titles unchanged (no /rename run in CC).
        src_cwd = src_dir_alpha.parent.parent
        renamed_dir = src_cwd / "cc-sessions" / "20260601-alpha-renamed"
        renamed_dir.mkdir(parents=True)
        (renamed_dir / "working").mkdir()
        (renamed_dir / "out").mkdir()

        # The renamed tag is now recorded in sessions.db (session_tags table),
        # keyed by UUID. The tmp_home fixture sets CCST_SESSIONS_DIR so both the
        # in-process write here and the subprocess lookup target the same file.
        import os as _os
        from cc_session_tools.lib import sessions_db
        db_path = Path(_os.environ["CCST_SESSIONS_DIR"]) / "sessions.db"
        sessions_db.write_tag(uuid_alpha, "alpha-renamed", path=db_path)
        # custom_titles in the jsonl still has the OLD name: fine, that's the
        # bug scenario. The sessions.db tag row is the only hint.

        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(renamed_dir),
            "--dst-cwd", str(dst_cwd),
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, (
            f"MOVE after RENAME failed; sessions.db tag lookup did not work.\n"
            f"stdout:\n{out}\nstderr:\n{err}"
        )
        # Correct uuid (alpha) was used, not beta.
        dst_key_dir = tmp_home / ".claude" / "projects" / encode_cwd(str(dst_cwd))
        assert (dst_key_dir / f"{uuid_alpha}.jsonl").is_file(), (
            f"Expected alpha uuid {uuid_alpha} in dst, but not found"
        )

    def test_single_session_still_works_without_tag_file(
            self, tmp_home, projects_root, roots_file, make_session):
        """Regression: with only one session in the project key (single-candidate
        path, step 2), the .tag file step is skipped. Must still succeed."""
        src_dir, _, uuid = make_session("proj", "20260601-solo")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert (dst_cwd / "cc-sessions" / "20260601-solo").is_dir()


class TestSessionsDbSync:
    """Regression: move/rename must re-key the sessions.db `sessions` table.

    That table is keyed by (project_dir, basename) and does NOT follow a
    filesystem move — before the SQLite migration the .last-opened/.last-active
    sentinels lived inside cc-sessions/<tag>/ and moved with the directory for
    free. Now they are rows keyed by (project_dir, basename); without an
    explicit re-key the old row is stale and no destination row exists, so
    ccr/ccs can no longer enumerate the moved session.
    """

    def _db_path(self) -> Path:
        import os as _os
        return Path(_os.environ["CCST_SESSIONS_DIR"]) / "sessions.db"

    def _row(self, project_dir: Path, basename: str):
        from cc_session_tools.lib import sessions_db
        rows = sessions_db.list_sessions(
            project_dir=project_dir, path=self._db_path())
        return next((r for r in rows if r.basename == basename), None)

    def test_move_and_rename_rekeys_sessions_row(
            self, tmp_home, projects_root, roots_file, make_session):
        """MOVE+RENAME: source row deleted, destination row present with the
        source's last_opened/last_active timestamps preserved."""
        from cc_session_tools.lib import sessions_db
        src_dir, _, uuid = make_session("src-proj", "20260503-source")
        src_cwd = projects_root / "src-proj"
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        db_path = self._db_path()
        sessions_db.ensure_session_row(
            src_cwd, "20260503-source", uuid=uuid, path=db_path, machine="laptop-a")
        sessions_db.touch_last_opened(
            src_cwd, "20260503-source", uuid=uuid, path=db_path, when=1000.0)
        sessions_db.touch_last_active(
            src_cwd, "20260503-source", uuid=uuid, path=db_path, when=2000.0)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        assert self._row(src_cwd, "20260503-source") is None, (
            "stale source row must be deleted after MOVE+RENAME")
        dst_row = self._row(dst_cwd, "20260503-renamed")
        assert dst_row is not None, (
            "destination row must exist so ccr/ccs can enumerate the session")
        assert dst_row.last_opened == 1000.0
        assert dst_row.last_active == 2000.0
        assert dst_row.machine == "laptop-a"

    def test_rename_only_rekeys_sessions_row(
            self, tmp_home, projects_root, roots_file, make_session):
        """RENAME-only (project_dir unchanged, basename changes): row is
        re-keyed to the new basename."""
        from cc_session_tools.lib import sessions_db
        src_dir, _, uuid = make_session("proj", "20260503-old")
        cwd = projects_root / "proj"
        db_path = self._db_path()
        sessions_db.touch_last_active(
            cwd, "20260503-old", uuid=uuid, path=db_path, when=3000.0)

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260503-new",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        assert self._row(cwd, "20260503-old") is None
        dst_row = self._row(cwd, "20260503-new")
        assert dst_row is not None
        assert dst_row.last_active == 3000.0

    def test_pre_migration_session_gets_destination_row(
            self, tmp_home, projects_root, roots_file, make_session):
        """No source row (pre-migration session whose sentinels were flat
        files): the move still creates a destination row for discoverability,
        and there is nothing to delete."""
        src_dir, _, uuid = make_session("src-proj", "20260503-source")
        src_cwd = projects_root / "src-proj"
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        # Deliberately seed NO sessions.db row for the source.

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--rename-tag", "20260503-renamed",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        assert self._row(src_cwd, "20260503-source") is None
        dst_row = self._row(dst_cwd, "20260503-renamed")
        assert dst_row is not None, (
            "destination row must be created even when no source row existed")

    def test_move_leaves_a_sibling_forks_row_untouched(
            self, tmp_home, projects_root, roots_file, make_session):
        """A forked basename has two sessions.db rows (two uuids). Moving one specific
        transcript (the one discover_session_jsonl() resolves for this invocation) must
        re-key only that row - a sibling fork's transcript is untouched by this move, so
        its row must stay exactly where it was (design.md's corrected Decision 11 in
        openspec/changes/release-3-0-0/: re-keying it too would point it at a project_dir
        its real .jsonl never moved to)."""
        from cc_session_tools.lib import sessions_db

        src_dir, _, moved_uuid = make_session("src-proj", "20260503-forked")
        src_cwd = projects_root / "src-proj"
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        db_path = self._db_path()
        sibling_uuid = "sibling-fork-uuid"
        sessions_db.touch_last_active(
            src_cwd, "20260503-forked", uuid=moved_uuid, path=db_path, when=1000.0
        )
        sessions_db.touch_last_active(
            src_cwd, "20260503-forked", uuid=sibling_uuid, path=db_path, when=2000.0
        )

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", moved_uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        src_rows = sessions_db.list_sessions(project_dir=src_cwd, path=db_path)
        assert [r.uuid for r in src_rows] == [sibling_uuid], (
            "sibling fork's row must remain at the source, untouched")
        dst_rows = sessions_db.list_sessions(project_dir=dst_cwd, path=db_path)
        assert [r.uuid for r in dst_rows] == [moved_uuid]


class TestTombstoneChainWording:
    """Fix B: TOMBSTONE.md and jsonl tombstone notice must include a
    chain-traversal note so users following a double-moved session
    know to follow the TOMBSTONE.md chain."""

    def test_tombstone_md_includes_chain_note(
            self, tmp_home, projects_root, roots_file, make_session):
        """TOMBSTONE.md written by a MOVE must include the chain-traversal note."""
        src_dir, _, uuid = make_session("src-proj", "20260601-source")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        tombstone_md = src_dir / "TOMBSTONE.md"
        assert tombstone_md.is_file()
        text = tombstone_md.read_text()
        assert "follow the chain" in text, (
            f"TOMBSTONE.md missing chain-traversal note:\n{text}"
        )
        assert "TOMBSTONE.md" in text

    def test_jsonl_tombstone_notice_includes_chain_note(
            self, tmp_home, projects_root, roots_file, make_session):
        """The jsonl tombstone user-record content must include the chain note."""
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260601-source")
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--dst-cwd", str(dst_cwd),
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        # Read the appended tombstone records from the source jsonl.
        records = [json.loads(l) for l in src_jsonl.read_text().splitlines() if l.strip()]
        tombstone_user = next(
            (r for r in records if r.get("type") == "user" and "[TOMBSTONE]" in
             (r.get("message", {}).get("content", "") or "")),
            None,
        )
        assert tombstone_user is not None, "No tombstone user record found in source jsonl"
        notice_text = tombstone_user["message"]["content"]
        assert "follow the chain" in notice_text, (
            f"Jsonl tombstone notice missing chain note:\n{notice_text}"
        )

    def test_rename_tombstone_md_includes_chain_note(
            self, tmp_home, projects_root, roots_file, make_session):
        """RENAME-only TOMBSTONE.md must also include the chain-traversal note."""
        src_dir, _, uuid = make_session("proj", "20260601-old-tag")

        rc, out, err = _run(
            "--src-session", str(src_dir),
            "--rename-tag", "20260601-new-tag",
            "--uuid", uuid,
            "--execute",
            env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"

        tombstone_md = src_dir / "TOMBSTONE.md"
        assert tombstone_md.is_file()
        text = tombstone_md.read_text()
        assert "follow the chain" in text, (
            f"RENAME TOMBSTONE.md missing chain note:\n{text}"
        )


def _key_dir(tmp_home: Path, cwd: Path) -> Path:
    return tmp_home / ".claude" / "projects" / encode_cwd(str(cwd))


def _append_record(jsonl: Path, record: dict | str) -> None:
    """Append one line to a transcript and keep it idle for the liveness check."""
    line = record if isinstance(record, str) else json.dumps(record)
    with jsonl.open("a") as fh:
        fh.write(line + "\n")
    idle_at = jsonl.stat().st_mtime - 120
    os.utime(jsonl, (idle_at, idle_at))


class TestCwdInsideTranscriptDir:
    """Regression: a session that cd-ed into its own ~/.claude/projects/<src-key>
    directory records that path as cwd. The key rewrite maps it to <dst-key>,
    which verification must accept."""

    def test_move_passes_verification(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        src_key_dir = src_jsonl.parent
        _append_record(src_jsonl, {
            "type": "user", "uuid": "u2", "parentUuid": "a1",
            "timestamp": "2026-05-03T13:01:00.000Z", "cwd": str(src_key_dir),
            "sessionId": uuid, "message": {"role": "user", "content": "ls"},
        })
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()

        rc, out, err = _run(
            "--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
            "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)},
        )
        assert rc == 0, f"{err}\n{out}"
        assert "RESULT              : PASS" in out
        dst_key_dir = _key_dir(tmp_home, dst_cwd)
        cwds = {json.loads(l).get("cwd") for l in
                (dst_key_dir / f"{uuid}.jsonl").read_text().splitlines()}
        assert str(dst_key_dir) in cwds
        assert str(src_key_dir) not in cwds


class TestFailedVerifyRollsBack:
    """A strict verification failure removes exactly what the run created, so
    the same command can be re-run once the cause is fixed."""

    def _broken_source(self, make_session):
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        # Copied verbatim, so the destination has an invalid JSON line.
        _append_record(src_jsonl, "this is not json")
        return src_dir, src_jsonl, uuid

    def test_rollback_and_rerun(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = self._broken_source(make_session)
        src_before = src_jsonl.read_bytes()
        src_listing = sorted(p.relative_to(src_dir) for p in src_dir.rglob("*"))
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        dst_key_dir = _key_dir(tmp_home, dst_cwd)
        dst_key_dir.mkdir(parents=True)  # pre-existing: must survive rollback
        args = ("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                "--uuid", uuid, "--execute")

        rc, out, err = _run(*args, env={"HOME": str(tmp_home)})
        assert rc == 1, f"{err}\n{out}"
        assert "VERIFY: FAIL" in out
        dst_session_dir = dst_cwd / "cc-sessions" / "20260503-source"
        dst_jsonl = dst_key_dir / f"{uuid}.jsonl"
        assert f"removed {dst_jsonl}" in out
        assert f"removed {dst_session_dir}" in out
        assert f"removed {dst_cwd / 'cc-sessions'}" in out
        assert not dst_jsonl.exists()
        assert not (dst_cwd / "cc-sessions").exists()
        assert dst_key_dir.is_dir()
        assert src_jsonl.read_bytes() == src_before
        assert sorted(p.relative_to(src_dir) for p in src_dir.rglob("*")) == src_listing
        assert "move-session-cleanup-" not in out
        from cc_session_tools.lib import sessions_db
        assert sessions_db.list_sessions(project_dir=dst_cwd) == []
        assert sessions_db.lookup_tags([uuid]) == {}

        rc, out, err = _run(*args, env={"HOME": str(tmp_home)})
        assert rc == 1, f"{err}\n{out}"
        assert "ABORT" not in out + err
        assert "VERIFY: FAIL" in out

    def test_rollback_keeps_preexisting_cc_sessions_dir(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, _, uuid = self._broken_source(make_session)
        dst_cwd = projects_root / "dst-proj"
        other = dst_cwd / "cc-sessions" / "20260101-other"
        other.mkdir(parents=True)

        rc, out, err = _run(
            "--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
            "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)},
        )
        assert rc == 1, f"{err}\n{out}"
        assert other.is_dir()
        assert not (dst_cwd / "cc-sessions" / "20260503-source").exists()
        assert not _key_dir(tmp_home, dst_cwd).exists()


class TestCopyFailureRollsBack:
    """An exception during the copy (here an unreadable file in the session
    directory) removes what the run created, exactly as a failed verification
    does, and leaves the source untouched."""

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read a mode-000 file")
    def test_copy_error_rolls_back(
            self, tmp_home, projects_root, roots_file, make_session):
        src_dir, src_jsonl, uuid = make_session("src-proj", "20260503-source")
        unreadable = src_dir / "working" / "locked.txt"
        unreadable.write_text("x\n")
        unreadable.chmod(0)
        src_before = src_jsonl.read_bytes()
        dst_cwd = projects_root / "dst-proj"
        dst_cwd.mkdir()
        try:
            rc, out, err = _run(
                "--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)},
            )
        finally:
            unreadable.chmod(0o600)
        assert rc == 1, f"{err}\n{out}"
        assert "COPY: FAIL" in out
        dst_session_dir = dst_cwd / "cc-sessions" / "20260503-source"
        assert f"removed {dst_session_dir}" in out
        assert not (dst_cwd / "cc-sessions").exists()
        assert not _key_dir(tmp_home, dst_cwd).exists()
        assert src_jsonl.read_bytes() == src_before
        assert "Traceback" not in err


class TestStrictRootAutoRename:
    """A MOVE into a strict-root project whose only failure is the tag-prefix
    rule derives a compliant tag and continues as MOVE+RENAME."""

    NOTE = ("NOTE: tag changed from 20260101-scratch-tidy-garage to "
            "20260101-garden-tidy-garage (destination project 'garden' requires tag "
            "suffix to start with 'garden-')")

    @pytest.fixture
    def strict_root(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        root = tmp_path / "strict-root"
        root.mkdir()
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(root))
        return root

    def _src(self, make_session):
        return make_session("scratch", "20260101-scratch-tidy-garage")

    def test_dry_run_reports_derived_tag(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "garden"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, env={"HOME": str(tmp_home)})
        assert rc == 0, f"{err}\n{out}"
        assert "PLAN (MOVE+RENAME)" in out
        assert self.NOTE in out
        assert "dst tag            : 20260101-garden-tidy-garage" in out
        assert not (dst_cwd / "cc-sessions").exists()

    def test_execute_moves_under_derived_tag(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "garden"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)})
        assert rc == 0, f"{err}\n{out}"
        assert (dst_cwd / "cc-sessions" / "20260101-garden-tidy-garage").is_dir()
        executing = out.split("EXECUTING (MOVE+RENAME)", 1)[1]
        assert self.NOTE in executing.split("DONE", 1)[0]
        done = out.split("\nDONE\n", 1)[1]
        assert self.NOTE in done
        assert f"claude --resume {uuid}" in done
        assert "picker label '20260101-garden-tidy-garage'" in done
        dst_jsonl = _key_dir(tmp_home, dst_cwd) / f"{uuid}.jsonl"
        assert dst_jsonl.read_text().splitlines()[-2:] == _picker_label_lines(
            "20260101-garden-tidy-garage", uuid)

    def test_dashed_destination_project_gets_derived_tag(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "photo-archive"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)})
        assert rc == 0, f"{err}\n{out}"
        assert (dst_cwd / "cc-sessions" / "20260101-photo-archive-tidy-garage").is_dir()

    def test_no_auto_rename_restores_hard_failure(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "garden"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, "--no-auto-rename", "--execute",
                            env={"HOME": str(tmp_home)})
        assert rc != 0
        assert "must start with 'garden-'" in out + err
        assert "NOTE: tag changed" not in out + err
        assert not (dst_cwd / "cc-sessions").exists()

    def test_explicit_rename_tag_is_not_overridden(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "garden"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--rename-tag", "20260101-garage", "--uuid", uuid,
                            env={"HOME": str(tmp_home)})
        assert rc != 0
        assert "must start with 'garden-'" in out + err
        assert "NOTE: tag changed" not in out + err

    def test_other_failure_is_not_masked(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "my_garden"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, env={"HOME": str(tmp_home)})
        assert rc != 0
        assert "NOTE: tag changed" not in out + err
        assert "automatic tag derivation" not in out + err
        assert "must match" in out + err

    def test_missing_label_is_not_auto_renamed(
            self, tmp_home, roots_file, strict_root, make_session):
        # The suffix already starts with 'garden-' but has no alphanumeric label:
        # that is the label rule failing, not the prefix rule, so no tag is derived.
        src_dir, _, uuid = make_session("scratch", "20260101-garden-__")
        dst_cwd = strict_root / "garden"
        dst_cwd.mkdir()
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, env={"HOME": str(tmp_home)})
        assert rc != 0
        assert "must have a descriptive label" in out + err
        assert "NOTE: tag changed" not in out + err
        assert "automatic tag derivation" not in out + err

    def test_derived_tag_meets_the_clobber_check(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "garden"
        taken = dst_cwd / "cc-sessions" / "20260101-garden-tidy-garage"
        taken.mkdir(parents=True)
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)})
        assert rc != 0
        assert f"ABORT: destination already exists: {taken}" in out + err
        assert list(taken.iterdir()) == []

    def test_refusal_recipe_explains_the_derived_tag(
            self, tmp_home, roots_file, strict_root, make_session):
        src_dir, _, uuid = self._src(make_session)
        dst_cwd = strict_root / "garden"
        dst_cwd.mkdir()
        _write_process_record(tmp_home, os.getpid(), uuid)
        rc, out, err = _run("--src-session", str(src_dir), "--dst-cwd", str(dst_cwd),
                            "--uuid", uuid, "--execute", env={"HOME": str(tmp_home)})
        assert rc == 2, f"{err}\n{out}"
        assert self.NOTE in out
        assert "--rename-tag  20260101-garden-tidy-garage" in out
