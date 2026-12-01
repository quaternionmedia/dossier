"""The local status document, drawn.

Everything here takes a document shaped as `dossier.status.SCHEMA` and shows
what it says. Nothing here asks a service anything, and nothing here decides a
state: a row's state, address and sentence are the document's own words.

`table` is plain text, for a pipe or a log. `dossier.status_page` is the
terminal page over the same rows.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from dossier.status import REACHABLE, UNREACHABLE, UNREADABLE, problems

COLUMNS = ("service", "state", "address", "what it said")

# A state the document carries and this table has no colour for is drawn plain.
COLOURS = {REACHABLE: "green", UNREACHABLE: "red", UNREADABLE: "yellow"}


def rows(document: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """One row per service, in the document's order."""
    return [
        (entry["service"], entry["state"], entry["address"], entry["sentence"])
        for entry in document["services"]
    ]


def age(document: dict[str, Any], now: datetime | None = None) -> str:
    """How old the reading is, in words. The document's `read_at` is the clock."""
    read_at = datetime.strptime(document["read_at"], "%Y-%m-%dT%H:%M:%SZ")
    seconds = int(((now or datetime.now(UTC)) - read_at.replace(tzinfo=UTC))
                  .total_seconds())
    if seconds < 0:
        return "read in the future, by this clock"
    if seconds < 60:
        return f"read {seconds}s ago"
    if seconds < 3600:
        return f"read {seconds // 60}m ago"
    return f"read {seconds // 3600}h ago"


def table(document: Any) -> str:
    """The document as plain text: a line saying when, then one row each."""
    wrong = problems(document)
    if wrong:
        return "\n".join(["this is not a local status document:",
                          *(f"  {line}" for line in wrong)])

    drawn = rows(document)
    lines = [f"local status, read {document['read_at']}"]
    if not drawn:
        lines.append("no services are listed")
        return "\n".join(lines)

    widths = [max(len(COLUMNS[i]), *(len(row[i]) for row in drawn))
              for i in range(3)]
    for row in (COLUMNS, *drawn):
        lead = "  ".join(cell.ljust(width) for cell, width in zip(row[:3], widths, strict=True))
        lines.append(f"{lead}  {row[3]}")
    return "\n".join(lines)
