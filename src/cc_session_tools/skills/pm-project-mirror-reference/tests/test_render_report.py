"""Tests for ../scripts/render_report.py.

Run with:
    python3 -m pytest src/cc_session_tools/skills/pm-project-mirror-reference/tests

The script is exercised end-to-end via subprocess so argv handling, stdin
input, exit codes and the stdout/stderr split are what the tests assert on.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "render_report.py"

GMAIL_URL = "https://mail.google.com/mail/u/0/#all/FMfcgzExample1"


def corr_item(item_id: str, **overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": item_id,
        "sent": "2026-03-04 09:15",
        "direction": "in",
        "from": "Alex Example <alex@example.com>",
        "to": ["Sam Sample <sam@example.org>"],
        "summary": "Confirms the meeting date",
        "attachments": ["agenda.pdf"],
        "matter": "Example matter",
        "path": "/example/project/correspondence/2026.03.04-alex-example.md",
        "original": GMAIL_URL,
        "channel": "email",
        "status": "archived",
        "basis": "Dear Sam, further to our call",
    }
    item.update(overrides)
    return item


def corr_doc() -> dict[str, Any]:
    return {
        "kind": "correspondence",
        "candidates": ["m1", "m2", "m3"],
        "items": [
            corr_item("m1"),
            corr_item("m2", status="scheduled", direction="out"),
            corr_item(
                "m3",
                status="rejected",
                reason="Newsletter from Example Solicitors LLP",
                path=None,
                original=None,
            ),
        ],
    }


def rec_item(item_id: str, **overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": item_id,
        "start": "2026-03-05 14:00",
        "duration_min": 42,
        "participants": ["Alex Example", "Sam Sample"],
        "topic": "Weekly sync",
        "paths": ["/example/project/meetings/2026.03.05-sync.md"],
        "pdata_ids": [101, 102],
        "original": "dictum:rec-1",
        "status": "mirrored",
    }
    item.update(overrides)
    return item


def rec_doc() -> dict[str, Any]:
    return {
        "kind": "recording",
        "candidates": ["r1", "r2", "r3", "r4"],
        "items": [
            rec_item("r1"),
            rec_item("r2", status="ready", reason="Summary pending", paths=[], pdata_ids=[]),
            rec_item("r3", status="not-ready", reason="Still transcribing", paths=[], pdata_ids=[]),
            rec_item("r4", status="skipped", reason="Personal call", paths=[], pdata_ids=[]),
        ],
    }


def run(doc: Any, *, as_file: bool = False) -> subprocess.CompletedProcess[str]:
    text = doc if isinstance(doc, str) else json.dumps(doc)
    if as_file:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "in.json"
            p.write_text(text)
            return subprocess.run(
                [sys.executable, str(SCRIPT), str(p)], capture_output=True, text=True
            )
    return subprocess.run(
        [sys.executable, str(SCRIPT), "-"], input=text, capture_output=True, text=True
    )


class Base(unittest.TestCase):
    def assert_rejected(self, doc: Any, fragment: str) -> None:
        r = run(doc)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertIn(fragment, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)


class CorrespondenceTests(Base):
    def test_renders_both_tables_and_reconciliation(self) -> None:
        r = run(corr_doc())
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("Alex Example <alex@example.com>", out)
        self.assertIn(GMAIL_URL, out)
        self.assertIn("2026-03-04 09:15", out)
        self.assertIn("/example/project/correspondence/2026.03.04-alex-example.md", out)
        self.assertIn("Newsletter from Example Solicitors LLP", out)
        self.assertIn("Reconciliation: 3 candidates = 1 archived + 1 scheduled + 0 unsure + 1 rejected", out)
        self.assertTrue(out.rstrip().endswith("Archive complete."))

    def test_file_argument(self) -> None:
        r = run(corr_doc(), as_file=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Reconciliation:", r.stdout)

    def test_optional_fields_missing(self) -> None:
        item = {
            "id": "m1",
            "sent": "2026-03-04 09:15",
            "direction": "out",
            "from": "Alex Example",
            "to": ["Sam Sample"],
            "summary": "Short",
            "path": "/example/a.md",
            "original": "OFW-123",
            "status": "archived",
            "basis": "Hello",
        }
        r = run({"kind": "correspondence", "candidates": ["m1"], "items": [item]})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OFW-123", r.stdout)

    def test_empty_second_table_prints_none(self) -> None:
        doc = {"kind": "correspondence", "candidates": ["m1"], "items": [corr_item("m1")]}
        r = run(doc)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("None.", r.stdout)

    def test_unsure_counted(self) -> None:
        doc = {
            "kind": "correspondence",
            "candidates": ["m1", "m2"],
            "items": [
                corr_item("m1"),
                corr_item("m2", status="unsure", reason="Other matter invoice", path=None, original=None),
            ],
        }
        r = run(doc)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 candidates = 1 archived + 0 scheduled + 1 unsure + 0 rejected", r.stdout)
        self.assertIn("Other matter invoice", r.stdout)

    def test_escapes_pipes_and_newlines(self) -> None:
        doc = {
            "kind": "correspondence",
            "candidates": ["m1"],
            "items": [corr_item("m1", summary="a | b\nsecond line")],
        }
        r = run(doc)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("a \\| b second line", r.stdout)
        self.assertNotIn("a | b", r.stdout)
        rows = [ln for ln in r.stdout.splitlines() if ln.startswith("| m1")]
        self.assertEqual(len(rows), 1)

    def test_non_iso_date(self) -> None:
        doc = corr_doc()
        doc["items"][0]["sent"] = "04/03/2026 09:15"
        self.assert_rejected(doc, "sent")

    def test_date_without_time(self) -> None:
        doc = corr_doc()
        doc["items"][0]["sent"] = "2026-03-04"
        self.assert_rejected(doc, "sent")

    def test_impossible_date(self) -> None:
        doc = corr_doc()
        doc["items"][0]["sent"] = "2026-13-45 09:15"
        self.assert_rejected(doc, "sent")

    def test_unknown_status(self) -> None:
        doc = corr_doc()
        doc["items"][0]["status"] = "mirrored"
        self.assert_rejected(doc, "status")

    def test_relative_path(self) -> None:
        doc = corr_doc()
        doc["items"][0]["path"] = "correspondence/a.md"
        self.assert_rejected(doc, "path")

    def test_archived_without_basis(self) -> None:
        doc = corr_doc()
        del doc["items"][0]["basis"]
        self.assert_rejected(doc, "basis")

    def test_archived_with_blank_basis(self) -> None:
        doc = corr_doc()
        doc["items"][0]["basis"] = "   "
        self.assert_rejected(doc, "basis")

    def test_email_archived_needs_gmail_original(self) -> None:
        doc = corr_doc()
        doc["items"][0]["original"] = "FMfcgzExample1"
        self.assert_rejected(doc, "original")

    def test_non_email_archived_may_use_identifier(self) -> None:
        doc = corr_doc()
        doc["items"][0]["channel"] = "ofw"
        doc["items"][0]["original"] = "ofw-message-77"
        r = run(doc)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_candidate_without_item(self) -> None:
        doc = corr_doc()
        doc["candidates"].append("m4")
        self.assert_rejected(doc, "m4")

    def test_item_without_candidate(self) -> None:
        doc = corr_doc()
        doc["items"].append(corr_item("m9"))
        self.assert_rejected(doc, "m9")

    def test_duplicate_item_ids(self) -> None:
        doc = corr_doc()
        doc["items"].append(copy.deepcopy(doc["items"][0]))
        self.assert_rejected(doc, "m1")

    def test_second_table_item_needs_reason(self) -> None:
        doc = corr_doc()
        del doc["items"][2]["reason"]
        self.assert_rejected(doc, "reason")


class RecordingTests(Base):
    def test_recording_report(self) -> None:
        r = run(rec_doc())
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("Weekly sync", out)
        self.assertIn("/example/project/meetings/2026.03.05-sync.md", out)
        self.assertIn("Still transcribing", out)
        self.assertIn("Reconciliation: 4 candidates = 1 mirrored + 0 audio-only + 1 ready + 1 not-ready + 1 skipped", out)
        self.assertTrue(out.rstrip().endswith("Mirror complete."))

    def test_optional_fields_missing(self) -> None:
        item = {
            "id": "r1", "start": "2026-03-05 14:00", "paths": ["/example/a.md"],
            "pdata_ids": [1], "original": "dictum:rec-1", "status": "mirrored",
        }
        r = run({"kind": "recording", "candidates": ["r1"], "items": [item]})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("None.", r.stdout)

    def test_bad_start(self) -> None:
        doc = rec_doc()
        doc["items"][0]["start"] = "5 March 2026"
        self.assert_rejected(doc, "start")

    def test_correspondence_status_rejected(self) -> None:
        doc = rec_doc()
        doc["items"][0]["status"] = "archived"
        self.assert_rejected(doc, "status")

    def test_relative_path_in_list(self) -> None:
        doc = rec_doc()
        doc["items"][0]["paths"] = ["/example/ok.md", "rel/bad.md"]
        self.assert_rejected(doc, "paths")

    def test_id_sets_differ(self) -> None:
        doc = rec_doc()
        doc["candidates"].append("r5")
        self.assert_rejected(doc, "r5")


    def test_audio_only_is_listed_as_mirrored_with_its_status(self) -> None:
        doc = rec_doc()
        doc["items"][0]["status"] = "audio-only"
        r = run(doc)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| audio-only |", r.stdout.split("## Not mirrored")[0])
        self.assertIn("0 mirrored + 1 audio-only", r.stdout)
        doc["items"][0]["pdata_ids"] = []
        self.assert_rejected(doc, "audio-only item needs a non-empty pdata_ids list")

    def test_mirrored_needs_pdata_ids(self) -> None:
        for bad in (None, []):
            doc = rec_doc()
            doc["items"][0]["pdata_ids"] = bad
            self.assert_rejected(doc, "pdata_ids")

    def test_mirrored_needs_original(self) -> None:
        doc = rec_doc()
        doc["items"][0]["original"] = " "
        self.assert_rejected(doc, "original")

    def test_second_table_shows_choose_columns(self) -> None:
        doc = rec_doc()
        doc["items"][1].update(row=1, **{"class": "not_mirrored_ready"}, people="Alex Example",
                               link="https://example.com/recordings/r2")
        r = run(doc)
        self.assertEqual(r.returncode, 0, r.stderr)
        header = [ln for ln in r.stdout.splitlines() if ln.startswith("| Row")]
        self.assertEqual(len(header), 1)
        for col in ("ID", "Start", "Min", "Topic", "People", "Class", "Reason", "Original"):
            self.assertIn(col, header[0])
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("| 1 | r2")][0]
        self.assertIn("not_mirrored_ready", line)
        self.assertIn("Alex Example", line)
        self.assertIn("dictum:rec-1", line)

    def test_duplicate_row_numbers_rejected(self) -> None:
        doc = rec_doc()
        doc["items"][1].update(row=3)
        doc["items"][0].update(row=3)
        self.assert_rejected(doc, "duplicate row 3")

    def test_row_must_be_int(self) -> None:
        doc = rec_doc()
        doc["items"][1]["row"] = "one"
        self.assert_rejected(doc, "row")


def tri_item(item_id: str, **overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": item_id, "row": 1, "start": "2026-03-05 14:00", "duration_min": 30,
        "title": "Untitled call", "people": "Alex Example", "project": "proj-example",
        "confidence": "high", "evidence": "Mentions the example matter",
        "original": "https://example.com/recordings/" + item_id, "status": "suggested",
    }
    item.update(overrides)
    return item


def tri_doc() -> dict[str, Any]:
    return {
        "kind": "triage",
        "candidates": ["t1", "t2", "t3"],
        "considered_count": 10,
        "items": [
            tri_item("t1"),
            tri_item("t2", row=2, confidence="low"),
            tri_item("t3", status="unsure", reason="Could be two projects", project=None, row=None),
        ],
    }


class TriageTests(Base):
    def test_renders(self) -> None:
        r = run(tri_doc())
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("proj-example", out)
        self.assertIn("Could be two projects", out)
        self.assertIn("Reconciliation: 10 considered = 2 suggested + 1 unsure + 7 not suggested", out)
        self.assertTrue(out.rstrip().endswith("Triage complete."))
        self.assertTrue(any(ln.startswith("| 1 | t1") for ln in out.splitlines()))

    def test_considered_too_small(self) -> None:
        doc = tri_doc()
        doc["considered_count"] = 2
        self.assert_rejected(doc, "considered_count")

    def test_candidate_mismatch(self) -> None:
        doc = tri_doc()
        doc["candidates"].append("t9")
        self.assert_rejected(doc, "t9")

    def test_unsure_needs_reason(self) -> None:
        doc = tri_doc()
        del doc["items"][2]["reason"]
        self.assert_rejected(doc, "reason")

    def test_bad_confidence(self) -> None:
        doc = tri_doc()
        doc["items"][0]["confidence"] = "certain"
        self.assert_rejected(doc, "confidence")

    def test_suggested_needs_row_project_evidence(self) -> None:
        for field in ("row", "project", "evidence"):
            doc = tri_doc()
            doc["items"][0][field] = None
            self.assert_rejected(doc, field)

    def test_duplicate_row_numbers_rejected(self) -> None:
        doc = tri_doc()
        doc["items"][1]["row"] = 1
        self.assert_rejected(doc, "duplicate row 1")

    def test_bad_status(self) -> None:
        doc = tri_doc()
        doc["items"][0]["status"] = "mirrored"
        self.assert_rejected(doc, "status")


class CliTests(Base):
    def test_invalid_json(self) -> None:
        self.assert_rejected("{not json", "JSON")

    def test_unknown_kind(self) -> None:
        self.assert_rejected({"kind": "memo", "candidates": [], "items": []}, "kind")

    def test_missing_file(self) -> None:
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "/example/does-not-exist.json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertTrue(r.stderr.strip())

    def test_non_utf8_file_exits_2_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "in.json"
            p.write_bytes(b'{"kind": "\xff\xfe"}')
            r = subprocess.run([sys.executable, str(SCRIPT), str(p)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertNotIn("Traceback", r.stderr)

    def test_non_utf8_stdin_exits_2_without_traceback(self) -> None:
        r = subprocess.run([sys.executable, str(SCRIPT), "-"], input=b"\xff\xfe", capture_output=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_non_object_root(self) -> None:
        self.assert_rejected("[]", "object")


if __name__ == "__main__":
    unittest.main()
