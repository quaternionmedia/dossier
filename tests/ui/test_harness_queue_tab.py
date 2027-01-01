"""The Harness tab lists the questions waiting, and its field answers the first.

The client is stood in for, as in `test_harness_console.py`: what is under test
is the tab, drawn from a reading and answering the request it says it answers.
Each test names the mutation it was seen to fail under.
"""

from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine
from textual.widgets import Input, Static

from dossier.human import Ask, Monitor, Reading


def _app():
    from dossier.tui.app import DossierApp
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return DossierApp(session_factory=lambda: Session(engine))


THREE = Reading(asks=(Ask(id="oldest", prompt="The oldest?", options=("accept", "reject")),
                      Ask(id="middle", prompt="The middle?", options=("accept", "reject")),
                      Ask(id="newest", prompt="The newest?", options=("accept", "reject"))),
                shown=3, total=3)


def _question(app) -> str:
    return str(app.query_one("#harness-question", Static).render())


@pytest.mark.asyncio
async def test_the_tab_lists_what_is_waiting_and_holds_the_first():
    """Mutations: hold the last question listed -- the field answers one the
    tab does not mark; draw the first question alone -- the others are absent."""
    app = _app()
    app._refresh_harness_live = lambda: None
    async with app.run_test(size=(160, 50)) as pilot:
        await pilot.pause()
        app._activate_tab("tab-harness")
        await pilot.pause()
        app._harness_live_drawn(Monitor(reachable=True), THREE)
        await pilot.pause()
        shown = _question(app)
        assert "3 waiting, oldest first" in shown
        assert "> The oldest?" in shown
        assert "The middle?" in shown and "The newest?" in shown
        assert app._harness_request == "oldest"


@pytest.mark.asyncio
async def test_a_typed_answer_goes_to_the_question_the_tab_marks():
    """Mutation: hold the last question listed -- `newest` is answered."""
    app = _app()
    app._refresh_harness_live = lambda: None
    sent: list[tuple] = []
    app._answer_harness = lambda rid, text, by: sent.append((rid, text, by))
    app._harness_answerer = lambda: "Ada Lovelace"
    async with app.run_test(size=(160, 50)) as pilot:
        await pilot.pause()
        app._activate_tab("tab-harness")
        await pilot.pause()
        app._harness_live_drawn(Monitor(reachable=True), THREE)
        await pilot.pause()
        field = app.query_one("#harness-answer", Input)
        field.focus()
        field.value = "accept"
        await pilot.press("enter")
        await pilot.pause()
    assert sent == [("oldest", "accept", "Ada Lovelace")]


@pytest.mark.asyncio
async def test_a_queue_that_was_not_read_is_said_so_and_nothing_is_held():
    """Mutation: draw an unread queue as an empty one -- the tab says no
    question is waiting while the harness is down."""
    app = _app()
    app._refresh_harness_live = lambda: None
    async with app.run_test(size=(160, 50)) as pilot:
        await pilot.pause()
        app._activate_tab("tab-harness")
        await pilot.pause()
        app._harness_live_drawn(Monitor(reachable=False, problem="nothing answering"),
                                Reading(problem="nothing is answering at http://x"))
        await pilot.pause()
        assert "the queue was not read" in _question(app)
        assert "no question is waiting" not in _question(app)
        assert app._harness_request is None

