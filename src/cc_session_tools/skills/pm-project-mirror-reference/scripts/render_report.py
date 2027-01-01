#!/usr/bin/env python3
"""Validate a mirror run's verdicts and render the report as markdown.

Usage:
    render_report.py [PATH|-]

Reads JSON from PATH (or stdin when PATH is "-" or omitted) and prints the
markdown report to stdout. Exit 0 on success. On any validation failure,
prints a one-line reason to stderr, nothing to stdout, and exits 2.

Input:
    {"kind": "correspondence" | "recording" | "triage", "candidates": [ids], "items": [...]}

Correspondence item: id, sent ("yyyy-MM-dd HH:mm"), direction (in/out), from,
to (list), summary, attachments (list), matter, path (absolute), original,
channel (optional; "email" requires a https://mail.google.com/ original for
archived items), status (archived, scheduled, unsure, rejected), reason, basis
(required for archived).

Recording item: id, start ("yyyy-MM-dd HH:mm"), duration_min, participants,
topic, paths (absolute), pdata_ids, original, status (mirrored, audio-only,
ready, not-ready, skipped), reason. audio-only is a recording whose audio is
mirrored without a transcript or a summary.

Recording items in the second table may also carry row (int), class, people
and link; the table shows row, id, start, duration_min, topic, people, class,
reason and original. A mirrored or audio-only recording needs a non-empty
pdata_ids list and original.

Triage input adds considered_count (int, at least suggested + unsure) and
candidates are the ids of the suggested and unsure items. Triage item: id, row
(int, required for suggested), start, duration_min, title, people, project
(required for suggested), confidence (high, medium, low), evidence (required
for suggested), original, status (suggested, unsure), reason (required for
unsure). The reconciliation line is "N considered = S suggested + U unsure + K
not suggested".

Items whose status is in the second table (unsure, rejected / ready,
not-ready, skipped) require a reason. The candidate ids and item ids must be
equal as sets and item ids must be unique, so a missing verdict cannot be
reported as a complete run.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from typing import Any

GMAIL_PREFIX = "https://mail.google.com/"

MAIN_STATUSES = {
    "correspondence": ("archived", "scheduled"),
    "recording": ("mirrored", "audio-only"),
    "triage": ("suggested",),
}
SECOND_STATUSES = {
    "correspondence": ("unsure", "rejected"),
    "recording": ("ready", "not-ready", "skipped"),
    "triage": ("unsure",),
}
MAIN_COLUMNS = {
    "correspondence": [
        ("id", "ID"), ("sent", "Sent"), ("direction", "Dir"), ("from", "From"),
        ("to", "To"), ("summary", "Summary"), ("attachments", "Attachments"),
        ("matter", "Matter"), ("path", "Archived file"), ("original", "Original"),
        ("status", "Status"),
    ],
    "recording": [
        ("id", "ID"), ("start", "Start"), ("duration_min", "Min"),
        ("participants", "Participants"), ("topic", "Topic"), ("paths", "Files"),
        ("pdata_ids", "pdata ids"), ("original", "Original"), ("status", "Status"),
    ],
    "triage": [
        ("row", "Row"), ("id", "ID"), ("start", "Start"), ("duration_min", "Min"),
        ("title", "Title"), ("people", "People"), ("project", "Project"),
        ("confidence", "Confidence"), ("evidence", "Evidence"), ("original", "Original"),
    ],
}
SECOND_COLUMNS = {
    "correspondence": [
        ("id", "ID"), ("sent", "Sent"), ("from", "From"), ("summary", "Summary"),
        ("status", "Status"), ("reason", "Reason"),
    ],
    "recording": [
        ("row", "Row"), ("id", "ID"), ("start", "Start"), ("duration_min", "Min"),
        ("topic", "Topic"), ("people", "People"), ("class", "Class"),
        ("status", "Status"), ("reason", "Reason"), ("original", "Original"),
    ],
    "triage": [
        ("id", "ID"), ("start", "Start"), ("duration_min", "Min"), ("title", "Title"),
        ("people", "People"), ("confidence", "Confidence"), ("evidence", "Evidence"),
        ("original", "Original"), ("reason", "Reason"),
    ],
}
DATE_FIELD = {"correspondence": "sent", "recording": "start", "triage": "start"}
PATH_FIELD = {"correspondence": "path", "recording": "paths"}
COMPLETE_LINE = {
    "correspondence": "Archive complete.",
    "recording": "Mirror complete.",
    "triage": "Triage complete.",
}
CONFIDENCES = ("high", "medium", "low")


class ValidationError(ValueError):
    pass


def _fail(item_id: str, message: str) -> ValidationError:
    return ValidationError(f"item {item_id}: {message}")


def _check_iso_datetime(item_id: str, field: str, value: Any) -> None:
    if not isinstance(value, str):
        raise _fail(item_id, f"{field} must be 'yyyy-MM-dd HH:mm'")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        raise _fail(item_id, f"{field} must be 'yyyy-MM-dd HH:mm', got {value!r}") from None
    if parsed.strftime("%Y-%m-%d %H:%M") != value:
        raise _fail(item_id, f"{field} must be 'yyyy-MM-dd HH:mm', got {value!r}")


def _check_absolute(item_id: str, field: str, value: Any) -> None:
    if not isinstance(value, str) or not value.startswith("/"):
        raise _fail(item_id, f"{field} must be an absolute path, got {value!r}")


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_triage(item_id: str, status: str, item: dict[str, Any]) -> None:
    if item.get("confidence") not in CONFIDENCES:
        raise _fail(item_id, f"confidence must be one of {', '.join(CONFIDENCES)}")
    if status == "suggested":
        row = item.get("row")
        if not isinstance(row, int) or isinstance(row, bool):
            raise _fail(item_id, "row must be an integer for a suggested item")
        if not _text(item.get("project")):
            raise _fail(item_id, "project is required for a suggested item")
        if not _text(item.get("evidence")):
            raise _fail(item_id, "evidence is required for a suggested item")
    elif not _text(item.get("reason")):
        raise _fail(item_id, "unsure item needs a non-empty reason")


def _validate_item(kind: str, item: Any) -> str:
    if not isinstance(item, dict) or not _text(item.get("id")):
        raise ValidationError("every item must be an object with a non-empty id")
    item_id: str = item["id"]
    status = item.get("status")
    allowed = MAIN_STATUSES[kind] + SECOND_STATUSES[kind]
    if status not in allowed:
        raise _fail(item_id, f"status must be one of {', '.join(allowed)}, got {status!r}")
    _check_iso_datetime(item_id, DATE_FIELD[kind], item.get(DATE_FIELD[kind]))
    if kind == "triage":
        _validate_triage(item_id, status, item)
        return item_id

    path_field = PATH_FIELD[kind]
    value = item.get(path_field)
    if kind == "correspondence":
        if status in MAIN_STATUSES[kind] or value is not None:
            _check_absolute(item_id, path_field, value)
        if status == "archived" and not _text(item.get("basis")):
            raise _fail(item_id, "archived item needs a non-empty basis")
        if status in MAIN_STATUSES[kind]:
            original = item.get("original")
            if not _text(original):
                raise _fail(item_id, "original is required")
            if item.get("channel") == "email" and status == "archived" and not str(original).startswith(GMAIL_PREFIX):
                raise _fail(item_id, f"original for an email must start with {GMAIL_PREFIX}")
    else:
        if item.get("row") is not None and (
            not isinstance(item["row"], int) or isinstance(item["row"], bool)
        ):
            raise _fail(item_id, "row must be an integer")
        if status in MAIN_STATUSES[kind]:
            if not isinstance(item.get("pdata_ids"), list) or not item["pdata_ids"]:
                raise _fail(item_id, f"{status} item needs a non-empty pdata_ids list")
            if not _text(item.get("original")):
                raise _fail(item_id, "original is required")
        if status in MAIN_STATUSES[kind] and not isinstance(value, list):
            raise _fail(item_id, f"{path_field} must be a list of absolute paths")
        if value is not None:
            if not isinstance(value, list):
                raise _fail(item_id, f"{path_field} must be a list of absolute paths")
            for p in value:
                _check_absolute(item_id, path_field, p)
    if kind != "triage" and status in SECOND_STATUSES[kind] and not _text(item.get("reason")):
        raise _fail(item_id, f"{status} item needs a non-empty reason")
    return item_id


def validate(doc: Any) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(doc, dict):
        raise ValidationError("input must be a JSON object")
    kind = doc.get("kind")
    if kind not in MAIN_STATUSES:
        raise ValidationError(
            f"kind must be 'correspondence', 'recording' or 'triage', got {kind!r}"
        )
    candidates = doc.get("candidates")
    items = doc.get("items")
    if not isinstance(candidates, list) or not isinstance(items, list):
        raise ValidationError("candidates and items must be lists")
    ids = [_validate_item(kind, item) for item in items]
    seen: set[str] = set()
    for item_id in ids:
        if item_id in seen:
            raise ValidationError(f"duplicate item id {item_id}")
        seen.add(item_id)
    seen_rows: set[int] = set()
    for item in items:
        row = item.get("row")
        if isinstance(row, int) and not isinstance(row, bool):
            if row in seen_rows:
                raise ValidationError(f"duplicate row {row}")
            seen_rows.add(row)
    cand = {str(c) for c in candidates}
    if len(cand) != len(candidates):
        raise ValidationError("duplicate candidate id")
    if cand != seen:
        no_verdict = sorted(cand - seen)
        no_candidate = sorted(seen - cand)
        parts = []
        if no_verdict:
            parts.append(f"candidates without a verdict row: {', '.join(no_verdict)}")
        if no_candidate:
            parts.append(f"items not in candidates: {', '.join(no_candidate)}")
        raise ValidationError("; ".join(parts))
    if kind == "triage":
        considered = doc.get("considered_count")
        if not isinstance(considered, int) or isinstance(considered, bool) or considered < len(items):
            raise ValidationError(
                "considered_count must be an integer at least the number of items"
            )
    return kind, items


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = "; ".join(str(v) for v in value)
    text = " ".join(str(value).split())
    return text.replace("|", "\\|")


def _table(columns: list[tuple[str, str]], rows: list[dict[str, Any]]) -> list[str]:
    if not rows:
        return ["None."]
    lines = ["| " + " | ".join(h for _, h in columns) + " |",
             "|" + "|".join("---" for _ in columns) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(k)) for k, _ in columns) + " |")
    return lines


def render(kind: str, items: list[dict[str, Any]], considered: int | None = None) -> str:
    main = [i for i in items if i["status"] in MAIN_STATUSES[kind]]
    second = [i for i in items if i["status"] in SECOND_STATUSES[kind]]
    counts = [
        f"{sum(1 for i in items if i['status'] == s)} {s}"
        for s in MAIN_STATUSES[kind] + SECOND_STATUSES[kind]
    ]
    headings = {"correspondence": "## Not archived", "recording": "## Not mirrored",
                "triage": "## Unsure"}
    out = ["## Suggested" if kind == "triage" else "## Items", ""]
    out += _table(MAIN_COLUMNS[kind], main)
    out += ["", headings[kind], ""]
    out += _table(SECOND_COLUMNS[kind], second)
    if kind == "triage":
        assert considered is not None
        s, u = len(main), len(second)
        recon = f"Reconciliation: {considered} considered = {s} suggested + {u} unsure + {considered - s - u} not suggested"
    else:
        recon = f"Reconciliation: {len(items)} candidates = " + " + ".join(counts)
    out += ["", recon, "", COMPLETE_LINE[kind]]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) > 2:
        print("usage: render_report.py [PATH|-]", file=sys.stderr)
        return 2
    source = argv[1] if len(argv) == 2 else "-"
    try:
        if source == "-":
            raw = sys.stdin.read()
        else:
            with open(source, encoding="utf-8") as fh:
                raw = fh.read()
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"invalid JSON: {exc}") from None
        kind, items = validate(doc)
    except (OSError, ValueError) as exc:  # ValidationError and UnicodeDecodeError are ValueErrors
        print(str(exc).replace("\n", " "), file=sys.stderr)
        return 2
    considered = doc["considered_count"] if kind == "triage" else None
    sys.stdout.write(render(kind, items, considered))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
