"""The personal-detail check: rejects real-looking details, accepts approved placeholders.

Sample values are assembled at runtime so this file does not trip the check it tests.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_pii.py"
AT = "@"


def run(tmp_path: Path, content: str, terms: str | None = None) -> subprocess.CompletedProcess[str]:
    (tmp_path / "sample.md").write_text(content, encoding="utf-8")
    terms_file = tmp_path / "terms"
    if terms is not None:
        terms_file.write_text(terms, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), "sample.md"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env={"CCST_PII_TERMS_FILE": str(terms_file)},
        check=False,
    )


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        ("see /home/" + "jsmith/notes", "home-path"),
        ("see /Users/" + "jsmith/notes", "home-path"),
        ("see /mnt/c/Users/" + "jsmith/notes", "home-path"),
        ("see C:\\Users\\" + "jsmith\\notes", "home-path"),
        ("mail jsmith" + AT + "mailprovider.com", "email"),
        ("ring 07912" + " 345678", "mobile"),
        ("ring 07912" + " 345 678", "mobile"),
        ("ring +44 (0)7912" + " 345678", "mobile"),
        ("dir -home-" + "jsmith-repos-x", "home-path"),
        ("dir c:\\\\users\\\\" + "jsmith", "home-path"),
    ],
)
def test_real_looking_details_are_rejected(tmp_path: Path, content: str, kind: str) -> None:
    result = run(tmp_path, "first line\n" + content + "\n")
    assert result.returncode == 1
    assert f"sample.md:2: {kind}" in result.stdout


@pytest.mark.parametrize(
    "content",
    [
        "/home/alice/x /Users/bob/x /mnt/c/Users/example/x",
        "/home/<name>/x /home/$USER/x /Users/{user}/x",
        "alice@example.com bob@sub.example.org x@host.invalid",
        "1+me@users.noreply.github.com noreply@anthropic.com",
        "uses: actions/checkout@v6.0.2 and pkg@1.2.3",
        "git@github.com:owner/repo.git",
        "ring 07700 900123",
        "/Users/jane.doe/x ~/cc/home/data <tmp>/home/.claude https://x.io/home/dashboard",
        "dir -home-alice-repos-x",
    ],
)
def test_placeholders_pass_without_approval(tmp_path: Path, content: str) -> None:
    result = run(tmp_path, content + "\n")
    assert result.returncode == 0, result.stdout


def test_private_term_is_reported_without_printing_it(tmp_path: Path) -> None:
    result = run(tmp_path, "about Zebedee here\n", terms="# comment\n\nnothing\n\\bzebedee\\b\n")
    assert result.returncode == 1
    assert "sample.md:1: private-term (entry 2)" in result.stdout
    assert "zebedee" not in (result.stdout + result.stderr).lower()


def test_private_term_in_a_file_path_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "zebedee.md").write_text("clean\n", encoding="utf-8")
    (tmp_path / "terms").write_text("zebedee\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "zebedee.md"],
        cwd=tmp_path, capture_output=True, text=True, check=False,
        env={"CCST_PII_TERMS_FILE": str(tmp_path / "terms")},
    )
    assert result.returncode == 1
    assert "zebedee" not in (result.stdout + result.stderr).lower()


def test_require_terms_fails_without_a_list(tmp_path: Path) -> None:
    (tmp_path / "sample.md").write_text("clean\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--require-terms", "sample.md"],
        cwd=tmp_path, capture_output=True, text=True, check=False,
        env={"CCST_PII_TERMS_FILE": str(tmp_path / "absent")},
    )
    assert result.returncode == 2


def test_invalid_private_entry_exits_2(tmp_path: Path) -> None:
    result = run(tmp_path, "clean\n", terms="(unclosed\n")
    assert result.returncode == 2
    assert "entry 1" in result.stderr
    assert "unclosed" not in result.stderr


def test_missing_terms_file_still_applies_general_patterns(tmp_path: Path) -> None:
    assert run(tmp_path, "clean\n").returncode == 0


def test_tracked_files_are_clean() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=REPO, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout
