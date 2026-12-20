import duplicates


def test_detects_pair_by_description(tmp_path):
    for n, body in [("count-words", "x" * 500), ("count-file-words", "y" * 50)]:
        d = tmp_path / n
        d.mkdir()
        (d / "SKILL.md").write_text(
            f"---\nname: {n}\ndescription: Count words in any file type.\n---\n{body}")
    pairs = duplicates.find_duplicate_pairs(tmp_path)
    assert len(pairs) == 1
    p = pairs[0]
    assert p.canonical == "count-words"      # larger body wins
    assert p.redundant == "count-file-words"
    assert p.reason == "description similarity"


def test_distinct_skills_not_flagged(tmp_path):
    for n, desc in [("a", "Book a train ticket."), ("b", "Reconcile expenses.")]:
        d = tmp_path / n
        d.mkdir()
        (d / "SKILL.md").write_text(f"---\nname: {n}\ndescription: {desc}\n---\nbody")
    assert duplicates.find_duplicate_pairs(tmp_path) == []
