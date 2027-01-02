"""Qualified names of projects and repos: `project:<name>` and `repo:<name>`."""
from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from cc_session_tools.lib import projects
from cc_session_tools.lib.pdata import repository, session_output, store, verify
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.projects import BadName, BareName, Ref

AWKWARD = ["a", "a.b", "a-b", "a--b", "project-alpha", "Alpha", "a b", "a_b", "x.git", "caf\u00e9"]


@pytest.fixture(autouse=True)
def both(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """The projects root and the repos root, both empty."""
    for name in ("cc", "repos", "db"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "cc"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(tmp_path / "repos"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    return tmp_path / "cc", tmp_path / "repos"


def _ignores_case(folder: Path) -> bool:
    (folder / "probe").mkdir()
    found = (folder / "PROBE").is_dir()
    (folder / "probe").rmdir()
    return found


@pytest.mark.parametrize("name", AWKWARD)
@pytest.mark.parametrize("kind", projects.KINDS)
def test_a_ref_reads_back_as_itself(kind: projects.Kind, name: str) -> None:
    assert projects.parse(str(Ref(kind, name))) == Ref(kind, name)


@pytest.mark.parametrize("name", ["", ".", "..", ".git", "a/b", "a\\b", "a:b", "project:a", "a\nb", "a\x7f"])
def test_a_bad_name_is_refused(name: str) -> None:
    with pytest.raises(BadName):
        projects.parse(f"project:{name}")


@pytest.mark.parametrize("text", ["alpha", "alpha.b", "projects:alpha", "Repo:alpha", ""])
def test_anything_without_a_kind_is_a_bare_name(text: str) -> None:
    with pytest.raises(BareName):
        projects.parse(text)


def test_a_path_names_the_folder_that_holds_it(both: tuple[Path, Path]) -> None:
    cc, repos = both
    (cc / "alpha" / "cc-sessions" / "x").mkdir(parents=True)
    (repos / "alpha" / ".worktrees" / "y" / "src").mkdir(parents=True)
    assert projects.parse(str(cc / "alpha" / "cc-sessions" / "x")) == Ref("project", "alpha")
    assert projects.parse("~/repos/alpha") == Ref("repo", "alpha")
    assert projects.of(repos / "alpha" / ".worktrees" / "y" / "src") == Ref("repo", "alpha")
    assert projects.of(cc) is None
    with pytest.raises(BadName, match="elsewhere"):
        projects.parse("~/elsewhere")


def test_the_kind_comes_from_the_root_and_not_from_git(both: tuple[Path, Path]) -> None:
    cc, repos = both
    (cc / "alpha" / ".git").mkdir(parents=True)
    (repos / "bravo").mkdir()
    assert list(projects.all_refs()) == [Ref("project", "alpha"), Ref("repo", "bravo")]


def test_all_refs_leaves_out_what_is_no_project(both: tuple[Path, Path]) -> None:
    cc, repos = both
    (cc / "alpha").mkdir()
    (cc / ".hidden").mkdir()
    (cc / "a:b").mkdir()
    (cc / "file").touch()
    (cc / "link").symlink_to(cc / "alpha")
    (repos / "out").symlink_to(cc / "alpha")
    assert projects.all_refs() == {Ref("project", "alpha"): (cc / "alpha").resolve()}


def test_one_folder_for_both_roots_holds_projects(both: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    cc, _ = both
    (cc / "alpha").mkdir()
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(cc))
    assert list(projects.all_refs()) == [Ref("project", "alpha")]


def test_resolve_tells_folder_store_and_nothing_apart(both: tuple[Path, Path]) -> None:
    cc, repos = both
    (cc / "alpha").mkdir()
    (repos / "alpha").mkdir()
    repository.connect("bravo").close()
    assert projects.resolve(Ref("project", "alpha")).folder == (cc / "alpha").resolve()
    assert projects.resolve(Ref("repo", "alpha")).folder == (repos / "alpha").resolve()
    bravo = projects.resolve(Ref("project", "bravo"))
    assert bravo.folder is None and bravo.has_store
    nothing = projects.resolve(Ref("project", "charlie"))
    assert nothing.folder is None and not nothing.has_store
    assert projects.resolve(Ref("project", "Alpha")).folder is None


def test_accents_match_in_either_unicode_form(both: tuple[Path, Path]) -> None:
    (both[0] / unicodedata.normalize("NFD", "café")).mkdir()
    assert projects.resolve(Ref("project", unicodedata.normalize("NFC", "café"))).folder is not None


@pytest.mark.parametrize("name", AWKWARD)
def test_a_folder_made_later_in_the_other_root_changes_nothing(both: tuple[Path, Path], name: str) -> None:
    cc, repos = both
    for first, later, kind in ((cc, repos, "project"), (repos, cc, "repo")):
        (first / name).mkdir()
        before = projects.resolve(projects.parse(f"{kind}:{name}"))
        (later / name).mkdir()
        assert projects.resolve(projects.parse(f"{kind}:{name}")) == before
        (first / name).rmdir()
        (later / name).rmdir()


# ---------- records ----------


@pytest.mark.parametrize("name", AWKWARD)
def test_a_bare_name_and_its_ref_give_the_same_record_name(both: tuple[Path, Path], name: str) -> None:
    (both[0] / name).mkdir()
    bare = projects.record_name(name)
    assert (bare.name, bare.ref) == (name, Ref("project", name))
    qualified = projects.record_name(f"project:{name}")
    assert (qualified.name, qualified.ref) == (name, None)


def test_a_name_that_is_only_a_repo_has_no_records_yet(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    for text in ("alpha", "repo:alpha"):
        with pytest.raises(projects.RepoHasNoRecords, match="repo:alpha.*later release"):
            projects.record_name(text)
    with pytest.raises(BadName, match="ccst pdata init --project project:alpha"):
        projects.record_name("project:alpha")
    assert projects.record_name("project:alpha", starts_project=True).name == "alpha"


def test_an_existing_store_stays_usable_beside_a_repo_of_its_name(both: tuple[Path, Path]) -> None:
    repository.connect("alpha").close()
    (both[1] / "alpha").mkdir()
    assert projects.record_name("alpha").ref == Ref("project", "alpha")
    assert projects.record_name("alpha").other == Ref("repo", "alpha")
    assert projects.record_name("project:alpha").name == "alpha"
    with pytest.raises(projects.RepoHasNoRecords):  # this would make the folder
        projects.record_name("alpha", makes_folder=True)


def test_a_new_project_still_needs_no_folder(both: tuple[Path, Path]) -> None:
    assert projects.record_name("alpha").name == projects.record_name("project:alpha").name == "alpha"


def test_an_unknown_repo_is_named_as_such(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    with pytest.raises(BadName, match="no repo:alhpa.*repo:alpha"):
        projects.record_name("repo:alhpa")


def test_the_wrong_case_is_refused_with_the_right_one(both: tuple[Path, Path]) -> None:
    cc, _ = both
    (cc / "alpha").mkdir()
    with pytest.raises(BadName, match="project:alpha"):
        projects.record_name("project:Alpha")
    if _ignores_case(cc):  # there the bare name opens the folder, as before
        assert projects.record_name("Alpha").ref == Ref("project", "alpha")
        with pytest.raises(BadName, match="project:alpha"):
            projects.record_name("project:Alpha", starts_project=True)


def test_the_wrong_case_of_a_store_without_a_folder_is_refused(both: tuple[Path, Path]) -> None:
    repository.connect("charlie").close()
    with pytest.raises(BadName, match="project:charlie"):
        projects.record_name("project:Charlie")


@pytest.mark.parametrize("has_folder", [True, False])
def test_the_form_of_an_accent_makes_no_second_project(both: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, has_folder: bool) -> None:
    typed, spelled = (unicodedata.normalize(form, "caf\u00e9") for form in ("NFC", "NFD"))
    if has_folder:
        (both[0] / spelled).mkdir()
    else:
        repository.connect(spelled).close()
    found = projects.record_name(f"project:{typed}").name
    assert found == (typed if (both[0] / typed).is_dir() or store.db_path(typed).exists() else spelled)
    monkeypatch.setattr(projects, "_opens", lambda _name: False)  # a file system that tells the two forms apart
    assert projects.record_name(f"project:{typed}").name == spelled


def test_a_colon_is_refused_below_the_command_line(both: tuple[Path, Path]) -> None:
    for name in ("project:alpha", "repo:alpha", "a:b"):
        for touch in (store.db_path, store.project_root, repository.connect):
            with pytest.raises(ValueError, match="invalid project name"):
                touch(name)
    assert list(both[0].iterdir()) == list((both[0].parent / "db").iterdir()) == []


def test_a_folder_with_a_colon_stops_no_sweep(both: tuple[Path, Path]) -> None:
    cc, _ = both
    for name in ("a:b", "alpha"):
        (cc / name / "cc-sessions").mkdir(parents=True)
    (cc.parent / "db" / "project:alpha.db").touch()
    assert [name for name, _root in session_output.discover_projects_with_sessions()] == ["alpha"]
    assert verify.discover_projects() == []
    assert project_of(str(cc / "a:b")) is None


# ---------- recipients ----------


def test_a_recipient_has_the_folders_spelling(both: tuple[Path, Path]) -> None:
    cc, repos = both
    (cc / "alpha").mkdir()
    (repos / "alpha").mkdir()
    assert projects.recipient("alpha").partition == "projects/alpha"
    assert projects.recipient("project:alpha").partition == "projects/alpha"
    assert projects.recipient("repo:alpha").partition == "repos/alpha"
    if _ignores_case(cc):
        assert projects.recipient("ALPHA").partition == "projects/alpha"
    with pytest.raises(BadName, match="repo:alpha"):
        projects.recipient("repo:ALPHA")


def test_an_unknown_recipient_is_refused_with_close_names(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    for text in ("alhpa", "project:alpha", "repo:alpah"):
        with pytest.raises(BadName, match="repo:alpha"):
            projects.recipient(text)
    for text in ("", "a:b", "projects:alpha"):
        with pytest.raises(BadName):
            projects.recipient(text)


def test_a_link_is_no_recipient(both: tuple[Path, Path]) -> None:
    cc, _ = both
    (cc / "alpha").mkdir()
    (cc / "bravo").symlink_to(cc / "alpha")
    (cc / "out").symlink_to(cc.parent)
    for text in ("bravo", "project:bravo"):
        with pytest.raises(BadName, match="project:alpha"):
            projects.recipient(text)
    with pytest.raises(BadName, match="link"):
        projects.recipient("out")


# ---------- the line for a bare name ----------

ALPHA = projects.Named("alpha", Ref("project", "alpha"))


@pytest.mark.parametrize("given", [["--project", "alpha"], ["--project=alpha"], ["--proj", "alpha"], ["--proj=alpha"]])
def test_the_line_shows_the_command_with_the_name_qualified(given: list[str]) -> None:
    line = projects.bare_note("ccst", ["pdata", "list", *given, "--group", "my notes"], "--project", "alpha", ALPHA)
    option = given[0].split("=")[0]
    wanted = f"{option}=project:alpha" if "=" in given[0] else f"{option} project:alpha"
    assert line.endswith(f"ccst pdata list {wanted} --group 'my notes'")


def test_the_line_changes_only_the_option() -> None:
    line = projects.bare_note("ccst", ["pdata", "add", "--content", "alpha", "--project", "alpha"], "--project", "alpha", ALPHA)
    assert line.endswith("ccst pdata add --content alpha --project project:alpha")


@pytest.mark.parametrize("body", ["one\ntwo", "x" * 500])
def test_the_line_stays_one_short_line(body: str) -> None:
    line = projects.bare_note("ccmsg", ["send", "--to-project", "alpha", "--body", body], "--to-project", "alpha", ALPHA)
    assert line.endswith("ccmsg send ... --to-project project:alpha")
    assert "\n" not in line and len(line) < 300


def test_the_line_for_an_argument_without_an_option() -> None:
    line = projects.bare_note("ccp", ["run", "alp", "--json"], None, "alp", ALPHA)
    assert line.endswith("ccp run project:alpha --json")


def test_the_line_names_the_other_kind_too() -> None:
    both_kinds = projects.Named("alpha", Ref("project", "alpha"), Ref("repo", "alpha"))
    assert "repo:alpha" in projects.bare_note("ccst", ["pdata", "list", "--project", "alpha"], "--project", "alpha", both_kinds)
