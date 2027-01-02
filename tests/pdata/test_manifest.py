from __future__ import annotations

import json

import pytest

from cc_session_tools.lib.pdata import manifest
from cc_session_tools.lib.refs import Ref


def test_manifest_entry_folder_owned_needs_no_group():
    entry = manifest.ManifestEntry(path="CLAUDE.md", classification="folder-owned")
    assert entry.record_group is None


def test_manifest_entry_db_owned_requires_record_group_and_strategy():
    with pytest.raises(ValueError, match="record_group"):
        manifest.ManifestEntry(path="ideas.csv", classification="db-owned")


def test_manifest_entry_db_owned_requires_valid_strategy():
    with pytest.raises(ValueError, match="strategy"):
        manifest.ManifestEntry(
            path="ideas.csv", classification="db-owned", record_group="ideas",
            strategy="not-a-real-strategy",
        )


def test_manifest_entry_rejects_invalid_classification():
    with pytest.raises(ValueError, match="classification"):
        manifest.ManifestEntry(path="x", classification="bogus")


def test_db_group_and_db_strategy_accessors():
    entry = manifest.ManifestEntry(
        path="ideas.csv", classification="db-owned", record_group="ideas",
        strategy="csv-rows",
    )
    assert entry.db_group() == "ideas"
    assert entry.db_strategy() == "csv-rows"


def test_db_group_asserts_on_folder_owned_entry():
    entry = manifest.ManifestEntry(path="CLAUDE.md", classification="folder-owned")
    with pytest.raises(AssertionError):
        entry.db_group()


def test_manifest_rejects_duplicate_entry_paths():
    """init_service.write()/_verify() key their per-entry bookkeeping by entry.path
    (`entry_rows: dict[str, list[tuple[int, ImportRow]]]`), and
    cutover.archive_entries renames each entry's source file by path once — two
    entries sharing a path would silently overwrite each other's tracked rows and
    then raise an unhandled FileNotFoundError on the second rename attempt, well
    after backup/verification already reported success. Reject the collision at
    construction so it can never reach write()."""
    with pytest.raises(ValueError, match="duplicate"):
        manifest.Manifest(
            project=Ref("project", "demo"),
            entries=[
                manifest.ManifestEntry(path="ideas.csv", classification="folder-owned"),
                manifest.ManifestEntry(path="ideas.csv", classification="folder-owned"),
            ],
        )


def test_save_then_load_round_trips(tmp_path):
    field = manifest.FieldSpec(name="priority", sql_type="INTEGER", column="priority")
    entries = [
        manifest.ManifestEntry(path="CLAUDE.md", classification="folder-owned"),
        manifest.ManifestEntry(
            path="ideas.csv", classification="db-owned", record_group="ideas",
            strategy="csv-rows", content_column="idea", fields=[field],
        ),
    ]
    m = manifest.Manifest(project=Ref("project", "demo"), entries=entries)
    path = tmp_path / "proposal.json"
    manifest.save(m, path)

    loaded = manifest.load(path)
    assert loaded.project == Ref("project", "demo")
    assert len(loaded.entries) == 2
    assert loaded.entries[1].fields[0].name == "priority"
    assert loaded.entries[1].fields[0].sql_type == "INTEGER"


def test_load_raises_value_error_on_missing_required_key(tmp_path):
    """A hand-edited proposal missing "project" must raise ValueError (caught by
    _cmd_pdata_init's exit-2 path), never an uncaught KeyError."""
    path = tmp_path / "proposal.json"
    path.write_text(json.dumps({"entries": [{"path": "x", "classification": "folder-owned"}]}))
    with pytest.raises(ValueError, match="malformed manifest"):
        manifest.load(path)


def test_load_raises_value_error_on_non_dict_entry(tmp_path):
    """A hand-edited proposal whose "entries" contains a non-object element must
    raise ValueError, never an uncaught AttributeError/TypeError."""
    path = tmp_path / "proposal.json"
    path.write_text(json.dumps({"project": "demo", "entries": ["not-an-object"]}))
    with pytest.raises(ValueError, match="malformed manifest"):
        manifest.load(path)


def test_load_or_create_writes_fresh_proposal_when_missing(tmp_path):
    project_root = tmp_path / "demo"
    project_root.mkdir()
    (project_root / "CLAUDE.md").write_text("# demo\n")
    proposal_path = project_root / "proposal.json"

    m = manifest.load_or_create(project_root, Ref("project", "demo"), proposal_path)
    assert proposal_path.exists()
    assert [e.path for e in m.entries] == ["CLAUDE.md"]


def test_load_or_create_never_overwrites_existing_proposal(tmp_path):
    project_root = tmp_path / "demo"
    project_root.mkdir()
    (project_root / "CLAUDE.md").write_text("# demo\n")
    proposal_path = project_root / "proposal.json"

    manifest.load_or_create(project_root, Ref("project", "demo"), proposal_path)
    # Hand-edit exactly as a human override would (spec §7.1 step 2).
    edited = manifest.load(proposal_path)
    edited.entries[0].reviewed = True
    manifest.save(edited, proposal_path)

    # A new file appears on disk between the two calls — must NOT be picked up,
    # and the hand-made edit must survive untouched.
    (project_root / "new-file.md").write_text("later\n")
    reloaded = manifest.load_or_create(project_root, Ref("project", "demo"), proposal_path)
    assert [e.path for e in reloaded.entries] == ["CLAUDE.md"]
    assert reloaded.entries[0].reviewed is True


def test_manifest_entry_defaults_migrated_at_and_preface_text_to_none():
    entry = manifest.ManifestEntry(path="CLAUDE.md", classification="folder-owned")
    assert entry.migrated_at is None
    assert entry.preface_text is None


def test_save_then_load_round_trips_migrated_at_and_preface_text(tmp_path):
    entry = manifest.ManifestEntry(
        path="ideas.csv", classification="db-owned", record_group="ideas",
        strategy="csv-rows", migrated_at="2026-09-07T18:00:00Z",
        preface_text="# provenance: generated 2026-08-12\n",
    )
    m = manifest.Manifest(project=Ref("project", "demo"), entries=[entry])
    path = tmp_path / "proposal.json"
    manifest.save(m, path)

    loaded = manifest.load(path)
    assert loaded.entries[0].migrated_at == "2026-09-07T18:00:00Z"
    assert loaded.entries[0].preface_text == "# provenance: generated 2026-08-12\n"


def test_load_tolerates_manifest_json_missing_migrated_at_and_preface_text(tmp_path):
    """A manifest written before this change existed has no "migrated_at"/"preface_text"
    keys at all — manifest.load must still construct a valid ManifestEntry (both fields
    default to None), not raise."""
    path = tmp_path / "proposal.json"
    path.write_text(json.dumps({
        "project": "demo",
        "entries": [{"path": "CLAUDE.md", "classification": "folder-owned"}],
    }))
    loaded = manifest.load(path)
    assert loaded.entries[0].migrated_at is None
    assert loaded.entries[0].preface_text is None


def test_load_or_create_passes_existing_record_groups_to_classifier(tmp_path):
    project_root = tmp_path / "demo"
    project_root.mkdir()
    (project_root / "notes.csv").write_text("x\n1\n")
    proposal_path = project_root / "proposal.json"

    m = manifest.load_or_create(
        project_root, Ref("project", "demo"), proposal_path,
        existing_record_groups=frozenset({"notes"}),
    )
    assert m.entries[0].record_group != "notes"
