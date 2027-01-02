"""Qualified names of projects and repos: `project:<name>` and `repo:<name>`."""
from __future__ import annotations

import os
import random
import shlex
import unicodedata
from pathlib import Path

import pytest

from cc_session_tools.lib import projects, roots
from cc_session_tools.lib.pdata import repository, session_output, store, verify
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.refs import KINDS, BadName, BareName, Kind, Ref, RepoHasNoRecords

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
@pytest.mark.parametrize("kind", KINDS)
def test_a_ref_reads_back_as_itself(kind: Kind, name: str) -> None:
    assert projects.parse(str(Ref(kind, name))) == Ref(kind, name)


BARE, BAD = BareName, BadName


@pytest.mark.parametrize(("text", "wanted"), [
    ("project:alpha", Ref("project", "alpha")), ("repo:alpha", Ref("repo", "alpha")),
    ("project:a.b-c_d e", Ref("project", "a.b-c_d e")), ("project:caf\u00e9", Ref("project", "caf\u00e9")),
    ("project:status", Ref("project", "status")), ("project:repo", Ref("project", "repo")), ("project:--all", Ref("project", "--all")),
    ("alpha", BARE), ("alpha.b", BARE), ("", BARE), ("projects:alpha", BARE), ("Repo:alpha", BARE), ("PROJECT:alpha", BARE),
    (" project:alpha", BARE), ("other:alpha", BARE), (":alpha", BARE), ("projects/alpha", BARE), ("./alpha", BARE), ("../alpha", BARE),
    ("project:", BAD), ("repo:", BAD), ("project:.", BAD), ("project:..", BAD), ("repo:.git", BAD), ("project:a/b", BAD),
    ("project:a\\b", BAD), ("project:a:b", BAD), ("project:project:a", BAD), ("project:repo:a", BAD), ("project:a\nb", BAD),
    ("project:a\x7f", BAD), ("project:/abs", BAD),
])
def test_the_parse_table(text: str, wanted: Ref | type[BadName]) -> None:
    if isinstance(wanted, Ref):
        assert projects.parse(text) == wanted
        return
    with pytest.raises(BadName) as refused:
        projects.parse(text)
    assert type(refused.value) is wanted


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
    repository.connect(Ref("project", "bravo")).close()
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


# ---------- stored forms ----------


def test_the_forms_of_a_ref() -> None:
    project, repo = Ref("project", "alpha"), Ref("repo", "alpha")
    assert [(str(ref), ref.relpath, ref.id_seed) for ref in (project, repo)] == [
        ("project:alpha", "projects/alpha", "alpha"), ("repo:alpha", "repos/alpha", "repo:alpha")]
    assert repo.fields == {"project": "repo:alpha", "ref": "repo:alpha", "kind": "repo", "name": "alpha"}
    assert Ref("project", "a b").quoted == "'project:a b'"


def test_the_stores_of_both_kinds_are_apart(both: tuple[Path, Path]) -> None:
    db = both[0].parent / "db"
    assert store.db_path(Ref("project", "alpha")) == db / "projects" / "alpha.db"
    assert store.db_path(Ref("repo", "alpha")) == db / "repos" / "alpha.db"


# ---------- records ----------


@pytest.mark.parametrize("name", AWKWARD)
def test_a_project_has_records(both: tuple[Path, Path], name: str) -> None:
    (both[0] / name).mkdir()
    (both[1] / name).mkdir()
    assert projects.with_records(Ref("project", name)) == Ref("project", name)


def test_a_repo_has_no_records_yet(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    with pytest.raises(RepoHasNoRecords, match="repo:alpha.*later release"):
        projects.with_records(Ref("repo", "alpha"))
    with pytest.raises(BadName, match="only repo:alpha.*ccst pdata init --project project:alpha"):
        projects.with_records(Ref("project", "alpha"))
    assert projects.with_records(Ref("project", "alpha"), starts_project=True) == Ref("project", "alpha")


def test_an_existing_store_stays_usable_beside_a_repo_of_its_name(both: tuple[Path, Path]) -> None:
    repository.connect(Ref("project", "alpha")).close()
    (both[1] / "alpha").mkdir()
    assert projects.with_records(Ref("project", "alpha")) == Ref("project", "alpha")
    with pytest.raises(BadName, match="has records but no folder"):
        projects.with_records(Ref("project", "alpha"), makes_folder=True)


def test_a_new_project_needs_no_folder(both: tuple[Path, Path]) -> None:
    assert projects.with_records(Ref("project", "alpha")) == Ref("project", "alpha")


def test_an_unknown_repo_is_named_as_such(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    with pytest.raises(BadName, match="no repo:alhpa.*repo:alpha"):
        projects.with_records(Ref("repo", "alhpa"))


def test_the_wrong_case_is_refused_with_the_right_one(both: tuple[Path, Path]) -> None:
    cc, _ = both
    (cc / "alpha").mkdir()
    with pytest.raises(BadName, match="project:alpha"):
        projects.with_records(Ref("project", "Alpha"))
    if _ignores_case(cc):
        with pytest.raises(BadName, match="project:alpha"):
            projects.with_records(Ref("project", "Alpha"), starts_project=True)


def test_the_wrong_case_of_a_store_without_a_folder_is_refused(both: tuple[Path, Path]) -> None:
    repository.connect(Ref("project", "charlie")).close()
    with pytest.raises(BadName, match="project:charlie"):
        projects.with_records(Ref("project", "Charlie"))


@pytest.mark.parametrize("has_folder", [True, False])
def test_the_form_of_an_accent_makes_no_second_project(both: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, has_folder: bool) -> None:
    typed, spelled = (Ref("project", unicodedata.normalize(form, "caf\u00e9")) for form in ("NFC", "NFD"))
    if has_folder:
        (both[0] / spelled.name).mkdir()
    else:
        repository.connect(spelled).close()
    found = projects.with_records(typed)
    assert found == (typed if (both[0] / typed.name).is_dir() or store.db_path(typed).exists() else spelled)
    monkeypatch.setattr(projects, "_opens", lambda _ref: False)  # a file system that tells the two forms apart
    assert projects.with_records(typed) == spelled


def test_a_folder_with_a_colon_stops_no_sweep(both: tuple[Path, Path]) -> None:
    cc, _ = both
    for name in ("a:b", "alpha"):
        (cc / name / "cc-sessions").mkdir(parents=True)
    (cc.parent / "db" / "projects").mkdir()
    (cc.parent / "db" / "projects" / "project:alpha.db").touch()
    assert [ref for ref, _root in session_output.discover_projects_with_sessions()] == [Ref("project", "alpha")]
    assert verify.discover_projects() == []
    assert project_of(str(cc / "a:b")) is None


# ---------- recipients ----------


def test_a_recipient_has_the_folders_spelling(both: tuple[Path, Path]) -> None:
    for root in both:
        (root / "alpha").mkdir()
    for kind in KINDS:
        assert projects.recipient(Ref(kind, "alpha")) == Ref(kind, "alpha")
        with pytest.raises(BadName, match=f"{kind}:alpha"):
            projects.recipient(Ref(kind, "ALPHA"))


def test_an_unknown_recipient_is_refused_with_close_names(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    for ref in (Ref("project", "alpha"), Ref("repo", "alpah")):
        with pytest.raises(BadName, match="Did you mean repo:alpha"):
            projects.recipient(ref)


def test_a_link_is_no_recipient(both: tuple[Path, Path]) -> None:
    cc, _ = both
    (cc / "alpha").mkdir()
    (cc / "bravo").symlink_to(cc / "alpha")
    (cc / "out").symlink_to(cc.parent)
    with pytest.raises(BadName, match="project:alpha"):
        projects.recipient(Ref("project", "bravo"))
    with pytest.raises(BadName, match="link"):
        projects.recipient(Ref("project", "out"))


# ---------- a bare name ----------


def _refused(text: str, argv: list[str], option: str | None = "--project", program: str = "ccst", **more: object) -> list[str]:
    with pytest.raises(BareName) as refused:
        projects.argument(text, program=program, argv=argv, option=option, **more)  # type: ignore[arg-type]
    return str(refused.value).splitlines()


@pytest.mark.parametrize("given", [["--project", "alpha"], ["--project=alpha"], ["--proj", "alpha"], ["--proj=alpha"]])
def test_the_refusal_holds_the_whole_corrected_command(both: tuple[Path, Path], given: list[str]) -> None:
    (both[0] / "alpha").mkdir()
    option = given[0].split("=")[0]
    wanted = f"{option}=project:alpha" if "=" in given[0] else f"{option} project:alpha"
    assert _refused("alpha", ["pdata", "list", *given, "--group", "my notes"]) == [
        "'alpha' does not say which kind it is. Nothing was read or changed.", f"  ccst pdata list {wanted} --group 'my notes'"]


def test_only_the_argument_changes(both: tuple[Path, Path]) -> None:
    (both[0] / "alpha").mkdir()
    assert _refused("alpha", ["pdata", "add", "--content", "alpha", "--project", "alpha"])[1:] == [
        "  ccst pdata add --content alpha --project project:alpha"]
    assert _refused("alpha", ["run", "alpha", "--json"], None, "ccp")[1:] == ["  ccp run project:alpha --json"]
    assert _refused("status", ["status", "status"], None, "ccp", always="project")[1:] == ["  ccp status project:status"]


def test_both_kinds_give_two_commands(both: tuple[Path, Path]) -> None:
    for root in both:
        (root / "alpha").mkdir()
    argv = ["pdata", "list", "--project", "alpha"]
    lines = ["  ccst pdata list --project project:alpha", "  ccst pdata list --project repo:alpha"]
    assert _refused("alpha", argv)[1:] == lines
    assert _refused("alpha", argv, repos_later="repos get records")[1:] == [
        *lines, "repo:alpha is a repo, and repos get records in a later release."]


def test_a_name_that_nothing_has_gives_the_near_ones(both: tuple[Path, Path]) -> None:
    (both[0] / "alpha").mkdir()
    (both[1] / "alphb").mkdir()
    line, = _refused("alpho", ["pdata", "list", "--project", "alpho"])
    assert line.endswith("No project and no repo has that name. Did you mean project:alpha or repo:alphb?")
    line, command = _refused("new", ["pdata", "init", "--project", "new"], always="project")
    assert line.endswith("No project and no repo has that name.") and command == "  ccst pdata init --project project:new"


def test_a_long_text_is_given_back_whole_and_control_characters_are_not(both: tuple[Path, Path]) -> None:
    (both[0] / "alpha").mkdir()
    for body in ("one\ntwo", "x" * 5000, "it's $HOME `id`"):
        argv = ["send", "--to-project", "alpha", "--body", body]
        command = "\n".join(_refused("alpha", argv, "--to-project", "ccmsg")[1:])
        assert shlex.split(command) == ["ccmsg", "send", "--to-project", "project:alpha", "--body", body]
    assert _refused("alpha", ["send", "--to-project", "alpha", "--body", "\x1b[2J"], "--to-project", "ccmsg")[1:] == [
        "  ccmsg send ... --to-project project:alpha"]


@pytest.mark.parametrize("text", ["", "a/b", "../alpha", "projects:alpha", ".git", "a\nb"])
def test_a_text_that_can_be_no_name_says_what_to_write(both: tuple[Path, Path], text: str) -> None:
    assert _refused(text, ["pdata", "list", "--project", text]) == [
        f"{text!r} names no project and no repo: write project:<name>, repo:<name>, or an absolute or ~ path"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_a_refusal_says_which_root_it_could_not_read(both: tuple[Path, Path]) -> None:
    (both[1] / "alpha").mkdir()
    both[0].chmod(0)
    try:
        line, command = _refused("alpha", ["pdata", "list", "--project", "alpha"])
    finally:
        both[0].chmod(0o755)
    assert f"{both[0].resolve()} cannot be read, so not every name is known" in line and command.endswith("repo:alpha")


# ---------- properties, over random names and folders ----------

LETTERS = ["a", "B", ".", "-", "_", " ", ":", "/", "'", "\u00e9", "e\u0301", "project:", "repo:", "$", "0"]


def _random_names(seed: int, many: int) -> list[str]:
    rng = random.Random(seed)
    return ["".join(rng.choices(LETTERS, k=rng.randint(1, 5))) for _ in range(many)]


def test_reading_what_was_written_gives_the_same_ref() -> None:
    read = 0
    for name in _random_names(1, 2000):
        for kind in KINDS:
            try:
                ref = Ref(kind, name)
            except BadName:
                with pytest.raises(BadName):
                    projects.parse(f"{kind}:{name}")
                continue
            read += 1
            assert projects.parse(str(ref)) == ref
            assert shlex.split(ref.quoted) == [str(ref)]
    assert read > 500


@pytest.mark.parametrize("seed", range(25))
def test_no_folder_made_or_removed_changes_what_a_text_means(both: tuple[Path, Path], seed: int) -> None:
    """A text either names the same project or repo whatever folders there are, or is refused whatever folders there are."""
    rng = random.Random(seed)
    names = [name for name in _random_names(seed, 30) if not projects.name_problem(name)][:6]
    texts = [*names, *(f"{kind}:{name}" for kind in KINDS for name in names)]

    def meanings() -> dict[str, Ref | type[BadName]]:
        found: dict[str, Ref | type[BadName]] = {}
        for text in texts:
            try:
                found[text] = projects.argument(text, program="ccst", argv=["--project", text], option="--project")
            except BadName as refused:
                found[text] = type(refused)
        return found

    wanted = meanings()
    assert all(wanted[name] is BareName for name in names) and len([ref for ref in wanted.values() if isinstance(ref, Ref)]) >= 2
    for _ in range(8):
        folder = rng.choice(both) / rng.choice(names)
        if roots.exact_child(folder.parent, folder.name):
            folder.rmdir()
        elif not folder.exists():
            folder.mkdir()
        assert meanings() == wanted
