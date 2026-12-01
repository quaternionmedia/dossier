"""Fixed local status documents, shared by the reading's tests and the page's.

A module of its own, because a builder living in whichever test file needed it
first couples two test files. Nothing here opens a socket: the reading is
taken through `httpx.MockTransport`.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from dossier import status
from dossier.loop import Service

READ_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)

UNSET = "DOSSIER_TEST_PORT_NOBODY_SETS"


def service(role: str, port: int, title: str) -> Service:
    """A service at a stated port, moved by a variable nobody sets."""
    return Service(role=role, repo=role, env_var=UNSET, default_port=port,
                   title=title, start=f"start {role}", required=False)


HARNESS = service("harness", 3141, "QMCP Server")
MAPS = service("maps", 2718, "codecarto")
SPEECH = service("speech", 8000, "Joe API")
PANEL = service("panel", 1618, "Dossier API")
EXAMPLE = (HARNESS, MAPS, SPEECH, PANEL)


def description(title: str | None = None, **info) -> httpx.Response:
    """A 200 carrying an OpenAPI `info` block with what is given and no more."""
    if title is not None:
        info["title"] = title
    return httpx.Response(200, json={"openapi": "3.1.0", "info": info})


def example_answers(request: httpx.Request) -> httpx.Response:
    """One service in each state, and one reachable with no version stated."""
    port = request.url.port
    if port == HARNESS.default_port:
        return description("QMCP Server", version="0.1.0")
    if port == MAPS.default_port:
        return description("codecarto")
    if port == SPEECH.default_port:
        return description("Apothecary API", version="0.1.0")
    raise httpx.ConnectError("refused", request=request)


def reading(handler, services=EXAMPLE, timeout: float = 2.0) -> dict:
    """The document `status.read` builds when every request meets `handler`."""
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return status.read(services=services, timeout=timeout, client=client,
                           now=READ_AT)


def example() -> dict:
    """The worked example `docs/status.md` prints."""
    return reading(example_answers)
