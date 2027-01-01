"""The local status page draws the document it is handed, and nothing else.

The page's source is a callable returning a document. Every test hands it a
fixed one, so what is asserted is what a reader of the page would see: the
rows, the line saying how old the reading is, and what the two keys do.
"""

from __future__ import annotations

import copy
from datetime import timedelta

from textual.widgets import DataTable, Static

from dossier.status_page import StatusApp
from tests import status_documents as docs

SLOW = 3600.0
"""An interval no test waits out, for the tests that are not about it."""


class Source:
    """Hands out documents in turn, the last one for ever, and counts asks."""

    def __init__(self, *documents):
        self.documents = list(documents)
        self.asked = 0

    def __call__(self):
        index = min(self.asked, len(self.documents) - 1)
        self.asked += 1
        return copy.deepcopy(self.documents[index])


def drawn(app) -> list[list[str]]:
    grid = app.query_one(DataTable)
    return [[str(cell) for cell in grid.get_row_at(index)]
            for index in range(grid.row_count)]


def read_line(app) -> str:
    return str(app.query_one("#read", Static).render())


async def test_there_is_one_row_per_service_in_the_documents_own_words(until):
    document = docs.example()
    document["services"][0]["sentence"] = "A sentence only [this] document has."
    app = StatusApp(Source(document), interval=SLOW)

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(pilot, lambda: app.query_one(DataTable).row_count)

        assert drawn(app) == [
            [e["service"], e["state"], e["address"], e["sentence"]]
            for e in document["services"]]
        assert [str(c.label) for c in app.query_one(DataTable).columns.values()
                ] == ["service", "state", "address", "what it said"]


async def test_the_page_says_how_old_the_reading_is(until):
    now = [docs.READ_AT + timedelta(seconds=42)]
    app = StatusApp(Source(docs.example()), interval=SLOW, clock=lambda: now[0])

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(pilot, lambda: "read 42s ago" in read_line(app))
        assert "2026-01-02T03:04:05Z" in read_line(app)

        now[0] = docs.READ_AT + timedelta(minutes=5)
        app.show_age()
        await pilot.pause()
        assert "read 5m ago" in read_line(app)


async def test_r_reads_again_and_draws_what_came_back(until):
    later = docs.example()
    later["services"][3]["state"] = "reachable"
    later["services"][3]["sentence"] = "Dossier API answered."
    source = Source(docs.example(), later)
    app = StatusApp(source, interval=SLOW)

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(pilot, lambda: app.query_one(DataTable).row_count)
        assert source.asked == 1
        assert drawn(app)[3][1] == "unreachable"

        await pilot.press("r")

        assert await until(pilot, lambda: source.asked == 2
                           and drawn(app)[3][1] == "reachable")
        assert drawn(app)[3][3] == "Dossier API answered."
        assert len(drawn(app)) == 4


async def test_the_interval_reads_again_without_a_key(until):
    source = Source(docs.example())
    app = StatusApp(source, interval=0.05)

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(pilot, lambda: source.asked >= 3, limit=2000)


async def test_q_quits(until):
    app = StatusApp(Source(docs.example()), interval=SLOW)

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(pilot, lambda: app.query_one(DataTable).row_count)
        await pilot.press("q")
        assert await until(pilot, lambda: not app.is_running)

    assert app.return_code == 0


async def test_a_document_with_another_schema_draws_no_rows_and_says_why(until):
    other = {**docs.example(), "schema": "dossier.local-status/2"}
    app = StatusApp(Source(other), interval=SLOW)

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(
            pilot, lambda: "not a local status document" in read_line(app))
        assert drawn(app) == []


async def test_a_reading_with_no_services_draws_an_empty_table(until):
    app = StatusApp(Source({**docs.example(), "services": []}), interval=SLOW)

    async with app.run_test(size=(140, 30)) as pilot:
        assert await until(pilot, lambda: "read " in read_line(app))
        assert drawn(app) == []
        assert "not a local status document" not in read_line(app)
