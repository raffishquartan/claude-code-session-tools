from __future__ import annotations

import io
from pathlib import Path

import pytest

from cc_session_tools.lib import prompts


@pytest.fixture
def fake_strict_root(tmp_path, monkeypatch):
    sr = tmp_path / "strict"
    sr.mkdir()
    monkeypatch.setattr(prompts, "strict_root_path", lambda: sr)
    return sr


def test_returns_tag_unchanged_when_not_under_strict_root(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "strict_root_path", lambda: tmp_path / "elsewhere")
    cwd = tmp_path / "myproj"
    cwd.mkdir()
    assert prompts.maybe_correct_tag(cwd, "tag-abc") == "tag-abc"


def test_returns_tag_unchanged_when_first_term_matches_project(fake_strict_root):
    cwd = fake_strict_root / "sandbox"
    cwd.mkdir()
    assert prompts.maybe_correct_tag(cwd, "sandbox-fix-bashrc") == "sandbox-fix-bashrc"


def test_typo_prompt_when_first_term_within_distance_2_and_user_accepts(fake_strict_root, capsys):
    cwd = fake_strict_root / "sandbox"
    cwd.mkdir()
    result = prompts.maybe_correct_tag(
        cwd, "sandbex-fix-bashrc", input_fn=lambda: "y"
    )
    assert result == "sandbox-fix-bashrc"
    err = capsys.readouterr().err
    assert "looks like a typo" in err
    assert "sandbox" in err


def test_typo_prompt_decline_exits(fake_strict_root):
    cwd = fake_strict_root / "sandbox"
    cwd.mkdir()
    with pytest.raises(SystemExit):
        prompts.maybe_correct_tag(cwd, "sandbex-foo", input_fn=lambda: "")


def test_typo_prompt_decline_with_n_exits(fake_strict_root):
    cwd = fake_strict_root / "sandbox"
    cwd.mkdir()
    with pytest.raises(SystemExit):
        prompts.maybe_correct_tag(cwd, "sandbex-foo", input_fn=lambda: "n")


def test_missing_prefix_prompt_when_first_term_far_from_all_projects_and_user_accepts(
    fake_strict_root, capsys
):
    (fake_strict_root / "sandbox").mkdir()
    (fake_strict_root / "gardening").mkdir()
    (fake_strict_root / "gcd").mkdir()
    cwd = fake_strict_root / "sandbox"
    result = prompts.maybe_correct_tag(
        cwd, "fix-bashrc", input_fn=lambda: "y"
    )
    assert result == "sandbox-fix-bashrc"
    err = capsys.readouterr().err
    assert "not a recognised project under the strict" in err


def test_missing_prefix_prompt_decline_exits(fake_strict_root):
    (fake_strict_root / "sandbox").mkdir()
    (fake_strict_root / "gardening").mkdir()
    cwd = fake_strict_root / "sandbox"
    with pytest.raises(SystemExit):
        prompts.maybe_correct_tag(cwd, "fix-bashrc", input_fn=lambda: "")


def test_no_prompt_when_first_term_close_to_another_project(fake_strict_root):
    # "gardenig" is distance 1 from "gardening" (sibling project), but
    # we're in sandbox/. We don't auto-correct cross-project; just leave the
    # tag alone (the validator may still complain, but no prompt fires).
    (fake_strict_root / "sandbox").mkdir()
    (fake_strict_root / "gardening").mkdir()
    cwd = fake_strict_root / "sandbox"
    assert prompts.maybe_correct_tag(cwd, "gardenig-foo") == "gardenig-foo"


def test_no_prompt_when_no_other_projects_and_first_term_far(fake_strict_root, capsys):
    # First term is far from current project (the only project), so the
    # missing-prefix prompt fires (vacuously true that all 0 others are far).
    cwd = fake_strict_root / "sandbox"
    cwd.mkdir()
    result = prompts.maybe_correct_tag(cwd, "wildlydifferent", input_fn=lambda: "y")
    assert result == "sandbox-wildlydifferent"


def test_missing_prefix_prompt_fires_when_first_term_distance_2_from_sibling(
    fake_strict_root, capsys
):
    # "get" is Levenshtein distance 2 from "gcd" (all three chars differ by
    # substitution). The real-world trigger: ccd "get-missing-png-files" from
    # gardening/ while gcd/ is a sibling project. The old guard used
    # TYPO_DISTANCE_LIMIT (2) for the sibling check, so distance==2 silently
    # suppressed the prompt and produced a bare validator error instead.
    # OTHER_PROJECT_DISTANCE_LIMIT (1) fixes this: only genuine single-char
    # near-misses suppress the prompt.
    (fake_strict_root / "gardening").mkdir()
    (fake_strict_root / "gcd").mkdir()
    cwd = fake_strict_root / "gardening"
    result = prompts.maybe_correct_tag(
        cwd, "get-missing-png-files", input_fn=lambda: "y"
    )
    assert result == "gardening-get-missing-png-files"
    err = capsys.readouterr().err
    assert "not a recognised project under the strict" in err


def test_dashed_project_name_with_matching_tag_is_unchanged_and_never_prompts(fake_strict_root):
    cwd = fake_strict_root / "photo-archive"
    cwd.mkdir()

    def no_input() -> str:
        raise AssertionError("must not prompt for a correct tag")

    assert (
        prompts.maybe_correct_tag(cwd, "photo-archive-tidy", input_fn=no_input)
        == "photo-archive-tidy"
    )


def test_dashed_project_typo_in_the_whole_project_name_is_corrected(fake_strict_root, capsys):
    cwd = fake_strict_root / "photo-archive"
    cwd.mkdir()
    result = prompts.maybe_correct_tag(cwd, "photo-archve-tidy", input_fn=lambda: "y")
    assert result == "photo-archive-tidy"
    assert "looks like a typo" in capsys.readouterr().err


def test_dashed_project_missing_prefix_is_offered_the_full_project_name(fake_strict_root, capsys):
    cwd = fake_strict_root / "photo-archive"
    cwd.mkdir()
    result = prompts.maybe_correct_tag(cwd, "zzzzzzzz-tidy", input_fn=lambda: "y")
    assert result == "photo-archive-zzzzzzzz-tidy"


def test_sibling_guard_uses_each_siblings_own_term_count(fake_strict_root):
    """A tag naming a one-term sibling must not trigger the missing-prefix prompt just
    because the current project has a dashed name (and the reverse)."""
    (fake_strict_root / "gcd").mkdir()
    cwd = fake_strict_root / "photo-archive"
    cwd.mkdir()

    def no_input() -> str:
        raise AssertionError("must not prompt")

    assert prompts.maybe_correct_tag(cwd, "gcd-foo", input_fn=no_input) == "gcd-foo"
    gcd = fake_strict_root / "gcd"
    assert prompts.maybe_correct_tag(gcd, "photo-archive-x", input_fn=no_input) == "photo-archive-x"


def test_typo_prompt_never_suggests_a_tag_without_a_label(fake_strict_root, capsys):
    cwd = fake_strict_root / "web-ui"
    cwd.mkdir()
    # 'web-ux' is the whole project name mistyped, with no label to keep: it is not
    # offered as a typo fix (the missing-prefix prompt may still ask).
    with pytest.raises(SystemExit):
        prompts.maybe_correct_tag(cwd, "web-ux", input_fn=lambda: "n")
    err = capsys.readouterr().err
    assert "looks like a typo" not in err


def test_no_typo_prompt_for_the_exact_name_of_another_project(fake_strict_root):
    for name in ("home", "hope"):
        (fake_strict_root / name).mkdir()
    # Any prompt would call input_fn and fail here.
    assert prompts.maybe_correct_tag(fake_strict_root / "home", "hope-server", input_fn=lambda: 1 / 0) == "hope-server"


def test_a_typo_of_a_dashed_project_is_offered_beside_a_project_named_by_its_first_term(fake_strict_root):
    for name in ("photo", "photo-archive"):
        (fake_strict_root / name).mkdir()
    cwd = fake_strict_root / "photo-archive"
    assert prompts.maybe_correct_tag(cwd, "photo-archve-tidy", input_fn=lambda: "y") == "photo-archive-tidy"
    assert prompts.maybe_correct_tag(cwd, "photo-tidy", input_fn=lambda: 1 / 0) == "photo-tidy"
