"""The local status document as a terminal page.

`StatusApp` draws `dossier.status_view.rows` of whatever document its source
hands it, and asks the source again on an interval and on a key. The source is
a callable: the page does not know how a reading is taken, and decides nothing
the document does not say.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Footer, Static

from dossier.status import problems
from dossier.status_view import COLOURS, COLUMNS, age, rows


class StatusApp(App):
    """One row per service, read again on an interval and on `r`."""

    TITLE = "local status"

    CSS = """
    #read { padding: 0 1; height: auto; }
    #services { height: 1fr; }
    """

    BINDINGS = [
        Binding("r", "refresh", "Read again"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        source: Callable[[], dict[str, Any]],
        interval: float = 5.0,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__()
        self.source = source
        self.interval = interval
        self.clock = clock or (lambda: datetime.now(UTC))
        self.document: Any = None

    def compose(self) -> ComposeResult:
        yield Static("reading...", id="read")
        yield DataTable(id="services", cursor_type="row", zebra_stripes=True)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(*COLUMNS)
        self.action_refresh()
        self.set_interval(self.interval, self.action_refresh)
        self.set_interval(1.0, self.show_age)

    def action_refresh(self) -> None:
        """Take the reading off the event loop, so a slow one cannot freeze it."""
        self.run_worker(self._take, thread=True, exclusive=True, group="read")

    def _take(self) -> None:
        document = self.source()
        self.call_from_thread(self.show, document)

    def show(self, document: Any) -> None:
        """Replace what is drawn with what this document says."""
        self.document = document
        grid = self.query_one(DataTable)
        grid.clear()
        if not problems(document):
            for service, state, address, sentence in rows(document):
                grid.add_row(
                    Text(service),
                    Text(state, style=COLOURS.get(state, "")),
                    Text(address),
                    Text(sentence),
                    key=service,
                )
        self.show_age()

    def show_age(self) -> None:
        if self.document is None:
            return
        wrong = problems(self.document)
        if wrong:
            line = "this is not a local status document: " + "; ".join(wrong)
        else:
            line = (f"{age(self.document, self.clock())}, at "
                    f"{self.document['read_at']}; every {self.interval:g}s "
                    f"and on r")
        self.query_one("#read", Static).update(line)
