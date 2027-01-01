"""dossier reads the questions the harness holds, oldest first, and says them for the Harness tab.

The harness is stood in for at `human._get`, so nothing here reaches one. Each
test names the mutation it was seen to fail under.
"""

from __future__ import annotations

from dossier import human
from dossier.human import Ask, Reading


def _rows(*ids: str) -> dict:
    return {"requests": [{"id": i, "prompt": f"Is {i} yours?", "status": "pending",
                          "options": ["accept", "reject", "later"]} for i in ids],
            "count": len(ids)}


def test_the_queue_is_asked_for_as_waiting_and_oldest_first(monkeypatch):
    """Mutations: leave `oldest_first` off -- the harness answers newest
    first; leave `status=pending` off -- answered questions are listed."""
    asked: list[str] = []

    def get(url):
        asked.append(url)
        return _rows("first", "second"), "", ""

    monkeypatch.setattr(human, "_get", get)
    reading = human.waiting(base="http://x", limit=7)
    assert asked == ["http://x/v1/human/requests?status=pending&oldest_first=true&limit=7"]
    assert [ask.id for ask in reading.asks] == ["first", "second"]
    assert reading.asks[0].options == ("accept", "reject", "later")
    assert (reading.shown, reading.more) == (2, 0)


def test_a_row_with_no_id_is_dropped_and_not_given_one(monkeypatch):
    """Mutation: keep a row that names nothing -- it is listed and cannot be answered."""
    monkeypatch.setattr(human, "_get", lambda url: (
        {"requests": [{"prompt": "nameless"}, "not a row", {"id": "kept", "prompt": "Kept?"}]}, "", ""))
    assert [ask.id for ask in human.waiting(base="http://x").asks] == ["kept"]


def _reading(count: int, options: tuple[str, ...] = ("accept", "reject")) -> Reading:
    asks = tuple(Ask(id=f"r{n}", prompt=f"Question {n}?", options=options) for n in range(1, count + 1))
    return Reading(asks=asks, shown=count, total=count)


def test_the_tab_says_how_many_wait_and_marks_the_one_the_field_answers():
    """Mutations: mark every row -- three open with `>`; leave the count off;
    leave the options off the rows."""
    lines = human.console(_reading(3)).splitlines()
    assert lines[0] == "3 waiting, oldest first. The field answers the first:"
    assert lines[1:] == ["> Question 1?  [accept / reject]",
                         "  Question 2?  [accept / reject]",
                         "  Question 3?  [accept / reject]"]


def test_the_tab_lists_the_next_few_and_counts_the_rest():
    """Mutations: list every question -- nine rows; say nothing of the rest."""
    lines = human.console(_reading(9, options=())).splitlines()
    assert lines[0].startswith("9 waiting")
    assert lines[1] == "> Question 1?"
    assert len(lines) == 1 + human.CONSOLE_ROWS + 1
    assert lines[-1] == "  and 4 more below these"
    assert "and" not in human.console(_reading(human.CONSOLE_ROWS)).splitlines()[-1]


def test_a_full_page_is_at_least_that_many():
    """Mutation: state a full page as the queue's size -- `at least` is absent."""
    assert human.console(_reading(4), asked=4).startswith("at least 4 waiting")
    assert human.console(_reading(4), asked=50).startswith("4 waiting")
    more = Reading(asks=_reading(2).asks, shown=2, total=6)
    assert human.console(more).startswith("at least 6 waiting")


def test_a_queue_that_was_not_read_is_not_an_empty_queue():
    """Mutation: say no question is waiting when the harness did not answer."""
    said = human.console(Reading(problem="nothing is answering at http://x"))
    assert said == "the queue was not read -- nothing is answering at http://x"
    assert human.console(Reading()) == "no question is waiting."


def test_the_tab_reads_a_page_of_the_queue_and_the_status(monkeypatch):
    """Mutation: ask for one row -- the tab can count one question at most."""
    asked: list[str] = []

    def get(url):
        asked.append(url)
        return ({"invocations": [{"status": "success"}]} if "invocations" in url
                else _rows("first", "second")), "", ""

    monkeypatch.setattr(human, "_get", get)
    status, queue = human.tab_reading(base="http://x")
    assert status.reachable and status.total == 1
    assert [ask.id for ask in queue.asks] == ["first", "second"]
    assert f"limit={human.PAGE}" in next(url for url in asked if "human/requests" in url)
