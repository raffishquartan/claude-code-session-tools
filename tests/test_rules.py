from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib import rules


@pytest.fixture
def projects_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A configured loose root with the env var set to point at it."""
    root = tmp_path / "projects-root"
    root.mkdir()
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(root))
    return root


class TestEncodeCwd:
    def test_encodes_absolute_path(self):
        assert rules.encode_cwd("/mnt/c/Users/foo") == "-mnt-c-Users-foo"

    def test_literal_examples(self):
        assert rules.encode_cwd("/r/my_proj/with space/.x") == "-r-my-proj-with-space--x"
        assert rules.encode_cwd("/r/a-b/c.d") == "-r-a-b-c-d"

    @pytest.mark.parametrize("path", [
        "/r/photo_archive", "/r/my project", "/r/a+b", "/r/it's", "/r/caf\u00e9", "/r/a~b",
    ])
    def test_every_non_alphanumeric_becomes_a_dash(self, path):
        import re
        assert rules.encode_cwd(path) == re.sub(r"[^a-zA-Z0-9]", "-", path)
        assert rules.encode_cwd(path).replace("-", "").isalnum()

    def test_underscore_and_dash_names_share_a_key_as_claude_code_does(self):
        assert rules.encode_cwd("/r/photo_archive") == rules.encode_cwd("/r/photo-archive")

    def test_other_encoders_agree_with_encode_cwd(self):
        from cc_session_tools.lib import rules as r
        from hooks import session_tag
        path = "/r/some_dir/with space/.dot"
        assert session_tag.encode_path(path) == r.encode_cwd(path)

    def test_encodes_root_only(self):
        assert rules.encode_cwd("/") == "-"

    def test_rejects_relative(self):
        with pytest.raises(ValueError, match="Expected absolute path"):
            rules.encode_cwd("relative/path")

    def test_encodes_dots_in_path(self):
        # Claude Code encodes a cwd by replacing both "/" and "." with "-", so a
        # dotted username (or any dotted path segment) must not leave a literal
        # "." in the resulting ~/.claude/projects/<encoded>/ directory name.
        assert (
            rules.encode_cwd("/Users/jane.doe/repos/foo")
            == "-Users-jane-doe-repos-foo"
        )


class TestValidateNewTag:
    def test_accepts_well_formed(self):
        assert rules.validate_new_tag("20260503-good-tag", "20260503-old") == ""

    def test_rejects_spaces(self):
        assert "must not contain spaces" in rules.validate_new_tag("20260503-bad tag", "20260503-old")

    def test_rejects_underscores(self):
        assert "underscores" in rules.validate_new_tag("20260503-bad_tag", "20260503-old")

    def test_rejects_double_dashes(self):
        assert "double-dashes" in rules.validate_new_tag("20260503-bad--tag", "20260503-old")

    def test_rejects_trailing_dash(self):
        err = rules.validate_new_tag("20260503-bad-", "20260503-old")
        assert "end with a dash" in err

    def test_rejects_no_date_prefix(self):
        assert "YYYYMMDD" in rules.validate_new_tag("just-a-name", "20260503-old")

    def test_rejects_changed_date_prefix(self):
        assert "date prefix is immutable" in rules.validate_new_tag("20260504-old-tag", "20260503-old-tag")


class TestValidateStrictProjectName:
    def test_accepts_lowercase_alphanumeric(self):
        assert rules.validate_strict_project_name("sandbox") == ""
        assert rules.validate_strict_project_name("a1") == ""

    def test_rejects_uppercase(self):
        assert "must match" in rules.validate_strict_project_name("SandBox")

    def test_accepts_single_inner_dashes(self):
        assert rules.validate_strict_project_name("one-shot") == ""
        assert rules.validate_strict_project_name("photo-archive") == ""
        assert rules.validate_strict_project_name("a-1-b") == ""

    @pytest.mark.parametrize("bad", ["-lead", "trail-", "dou--ble", "-", "one_shot", "One-Shot", ""])
    def test_rejects_malformed_dashes_underscores_and_uppercase(self, bad):
        assert "must match" in rules.validate_strict_project_name(bad)

    def test_dashed_project_tag_suffix_rules(self):
        assert rules.validate_strict_tag_suffix("photo-archive-cleanup", "photo-archive") == ""
        assert "must start with" in rules.validate_strict_tag_suffix("photo-cleanup", "photo-archive")
        assert "descriptive label" in rules.validate_strict_tag_suffix("photo-archive-", "photo-archive")


class TestValidateStrictTagSuffix:
    def test_accepts_project_prefix_with_label(self):
        assert rules.validate_strict_tag_suffix("sandbox-config-cleanup", "sandbox") == ""

    def test_rejects_missing_prefix(self):
        err = rules.validate_strict_tag_suffix("config-cleanup", "sandbox")
        assert "must start with" in err

    def test_rejects_bare_project_name(self):
        err = rules.validate_strict_tag_suffix("sandbox-", "sandbox")
        assert "descriptive label" in err

    def test_rejects_dashes_only_after_prefix(self):
        err = rules.validate_strict_tag_suffix("sandbox---", "sandbox")
        assert "alphanumeric character" in err


class TestValidateTagSuffixNoSpaces:
    def test_accepts_no_spaces(self):
        assert rules.validate_tag_suffix_no_spaces("foo-bar") == ""

    def test_rejects_with_spaces(self):
        assert "must not contain spaces" in rules.validate_tag_suffix_no_spaces("foo bar")


class TestMatchedSessionRoot:
    def test_returns_root_for_direct_subdir(self, tmp_path):
        root = tmp_path / "r"
        root.mkdir()
        cwd = root / "p"
        cwd.mkdir()
        assert rules.matched_session_root(cwd, [root]) == root

    def test_returns_none_when_grandchild(self, tmp_path):
        root = tmp_path / "r"
        nested = root / "child" / "grand"
        nested.mkdir(parents=True)
        assert rules.matched_session_root(nested, [root]) is None


class TestCheckSessionInit:
    def test_passes_when_cwd_under_repo_root_and_tag_clean(self, projects_root):
        cwd = projects_root / "myproj"
        cwd.mkdir()
        ok, errors = rules.check_session_init(cwd.resolve(), "any-tag")
        assert ok, errors

    def test_fails_when_tag_has_spaces(self, projects_root):
        cwd = projects_root / "myproj"
        cwd.mkdir()
        ok, errors = rules.check_session_init(cwd.resolve(), "tag with space")
        assert not ok
        assert any("must not contain spaces" in e for e in errors)

    def test_force_skips_root_check(self):
        outside = Path("/tmp/no-such-root/proj").resolve() if Path("/tmp").exists() else Path.cwd()
        ok, _ = rules.check_session_init(outside, "any-tag", force=True)
        assert ok

    def test_fails_with_marker_error_when_no_roots_configured(self, tmp_path):
        # Both env vars unset (autouse fixture clears them).
        ok, errors = rules.check_session_init(tmp_path, "any-tag")
        assert not ok
        joined = "\n".join(errors)
        assert "[CST-ROOTS-CONFIG-ERROR]" in joined
        assert "CLAUDE_SESSION_TOOLS_REPO_ROOT" in joined
        assert "CLAUDE_SESSION_TOOLS_PROJ_ROOT" in joined

    def test_strict_root_requires_project_prefix(self, tmp_path, monkeypatch):
        proj_root = tmp_path / "proj-root"
        proj_root.mkdir()
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(proj_root))
        cwd = proj_root / "sandbox"
        cwd.mkdir()
        ok, errors = rules.check_session_init(cwd.resolve(), "wrong-prefix")
        assert not ok
        assert any("must start with 'sandbox-'" in e for e in errors)

    def test_strict_root_accepts_project_prefixed_tag(self, tmp_path, monkeypatch):
        proj_root = tmp_path / "proj-root"
        proj_root.mkdir()
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(proj_root))
        cwd = proj_root / "sandbox"
        cwd.mkdir()
        ok, errors = rules.check_session_init(cwd.resolve(), "sandbox-do-the-thing")
        assert ok, errors

    def test_strict_root_accepts_dashed_project_with_prefixed_tag(self, tmp_path, monkeypatch):
        proj_root = tmp_path / "proj-root"
        proj_root.mkdir()
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(proj_root))
        cwd = proj_root / "photo-archive"
        cwd.mkdir()
        ok, errors = rules.check_session_init(cwd.resolve(), "photo-archive-tidy-up")
        assert ok, errors
        ok, errors = rules.check_session_init(cwd.resolve(), "photo-tidy-up")
        assert not ok
        assert any("must start with 'photo-archive-'" in e for e in errors)

    @pytest.mark.parametrize(("project", "other", "tag", "says"), [
        ("sandbox", "home", "home-server", "starts with the name of another project ('home')"),
        ("sandbox", "home", "home", "starts with the name of another project ('home')"),
        ("sandbox", "home", "hope-server", "looks like it starts with the name of another project ('home')"),
        ("sandbox", "photo-archive", "photo-archive-tidy", "starts with the name of another project ('photo-archive')"),
        ("photo-archive", "home", "home-server", "starts with the name of another project ('home')"),
        ("photo-archive", "photo", "photo-tidy", "starts with the name of another project ('photo')"),
    ])
    def test_a_tag_that_names_another_project_says_so_and_how_to_keep_it(
        self, tmp_path, monkeypatch, project, other, tag, says,
    ):
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path.resolve()))
        for name in (project, other, "other_folder"):
            (tmp_path / name).mkdir()
        ok, errors = rules.check_session_init((tmp_path / project).resolve(), tag)
        assert not ok and len(errors) == 1
        assert f"tag '{tag}' {says}, but this is project '{project}'" in errors[0]
        assert f"use the tag '{project}-{tag}'" in errors[0]
        assert f"in '{other}', start it from" in errors[0]
        assert rules.check_session_init((tmp_path / project).resolve(), f"{project}-{tag}")[0]

    def test_the_closest_then_the_longest_project_name_is_the_one_meant(self, tmp_path):
        for name in ("sandbox", "photo", "photo-archive", "phot", "not_a_project"):
            (tmp_path / name).mkdir()
        assert rules.other_project_named("photo-archive-x", tmp_path / "sandbox") == "photo-archive"
        assert rules.other_project_named("photo-x", tmp_path / "sandbox") == "photo"
        assert rules.other_project_named("not_a_project-x", tmp_path / "sandbox") is None

    def test_a_tag_without_a_label_is_not_taken_for_another_project(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path.resolve()))
        for name in ("home", "hone"):
            (tmp_path / name).mkdir()
        _, errors = rules.check_session_init((tmp_path / "home").resolve(), "home-")
        assert "must have a descriptive label" in errors[0]

    def test_strict_root_rejects_underscore_and_doubled_dash_project_dirs(self, tmp_path, monkeypatch):
        proj_root = tmp_path / "proj-root"
        proj_root.mkdir()
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(proj_root))
        for name in ("photo_archive", "photo--archive", "photo-"):
            cwd = proj_root / name
            cwd.mkdir()
            ok, errors = rules.check_session_init(cwd.resolve(), f"{name}-x")
            assert not ok, name
            assert any("must match" in e for e in errors), name

    def test_loose_root_does_not_apply_strict_naming(self, projects_root):
        # projects_root is configured as REPO_ROOT (loose), so any tag is fine.
        cwd = projects_root / "MyProject-with-dashes"
        cwd.mkdir()
        ok, errors = rules.check_session_init(cwd.resolve(), "anything-goes")
        assert ok, errors


def test_strict_project_name_rejects_trailing_newline():
    assert "must match" in rules.validate_strict_project_name("a-b\n")
