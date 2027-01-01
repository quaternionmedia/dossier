"""What is deployed on this machine, and whether each thing answers.

One reading, published as one document. Each service in `dossier.loop.LOCAL`
is asked a single question, `GET /openapi.json` on loopback, and lands in one
of three states:

- `reachable`: it answered, and the answer names the service expected there.
- `unreachable`: nothing answered. The connection was refused or timed out.
- `unreadable`: something answered, and it is not what was expected: another
  status, a body that is not a description, or another service's title.

Every probe is a read. Nothing here starts, stops, seeds or writes to a
service, and nothing here draws: `dossier.status_view` renders the document,
and any other front end reads the same document rather than asking again.

`null` and empty are different values throughout. `running: null` says no
description was read, so nothing is known about what is running. A `version`
of `null` inside `running` says the description was read and states none.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from dossier import __version__
from dossier.loop import LOCAL, Service, url_for
from dossier.threads import TIMEOUT

SCHEMA = "dossier.local-status/1"
"""The document's shape. A reader that does not know this value stops."""

REACHABLE = "reachable"
UNREACHABLE = "unreachable"
UNREADABLE = "unreadable"
STATES = (REACHABLE, UNREACHABLE, UNREADABLE)

ASKED = "/openapi.json"
"""The one path asked of every service: it carries a title and a version."""


def read(
    services: tuple[Service, ...] = LOCAL,
    timeout: float = TIMEOUT,
    client: Any = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Ask every service once and return the document. Never raises.

    `client` is an `httpx.Client`; one is made, and closed, when none is given.
    The services are asked side by side, so the reading takes one timeout
    rather than one per service that is down.
    """
    import httpx

    owned = client is None
    if owned:
        client = httpx.Client(timeout=timeout, follow_redirects=False)
    try:
        with ThreadPoolExecutor(max_workers=max(1, len(services))) as pool:
            entries = list(pool.map(lambda s: ask(s, client, timeout), services))
    finally:
        if owned:
            client.close()

    read_at = (now or datetime.now(UTC)).astimezone(UTC)
    return {
        "schema": SCHEMA,
        "read_at": read_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "read_by": {"name": "dossier", "version": __version__},
        "method": "GET",
        "timeout_seconds": timeout,
        "services": entries,
    }


def ask(service: Service, client: Any, timeout: float = TIMEOUT) -> dict[str, Any]:
    """One service's entry: where it is expected, and what was found there."""
    import httpx

    address = url_for(service)
    asked = f"{address}{ASKED}"
    entry: dict[str, Any] = {
        "service": service.role,
        "repository": service.repo,
        "address": address,
        "asked": asked,
        "moved_by": service.env_var,
        "start": service.start,
        "expected_title": service.title,
        "state": UNREACHABLE,
        "sentence": "",
        "http_status": None,
        "running": None,
    }

    try:
        answer = client.get(asked, timeout=timeout)
    except httpx.TimeoutException:
        entry["sentence"] = f"Nothing answered within {timeout:g} seconds."
        return entry
    except httpx.NetworkError as exc:
        refused = isinstance(exc, httpx.ConnectError)
        entry["sentence"] = (
            "Nothing answered: the connection was refused."
            if refused
            else f"Nothing answered: {type(exc).__name__}."
        )
        return entry
    except httpx.HTTPError as exc:
        entry["state"] = UNREADABLE
        entry["sentence"] = (
            f"Something answered, and not in readable HTTP: {type(exc).__name__}."
        )
        return entry

    entry["state"] = UNREADABLE
    entry["http_status"] = answer.status_code
    if answer.status_code != 200:
        entry["sentence"] = (
            f"Something answered with HTTP {answer.status_code} where a "
            f"description was expected."
        )
        return entry

    try:
        described = answer.json()
    except ValueError:
        entry["sentence"] = "Something answered, and what it sent is not JSON."
        return entry

    info = described.get("info") if isinstance(described, dict) else None
    if not isinstance(info, dict):
        entry["sentence"] = (
            "Something answered with JSON that is not a service description."
        )
        return entry

    title = _stated(info.get("title"))
    version = _stated(info.get("version"))
    entry["running"] = {"title": title, "version": version}

    if title is None:
        entry["sentence"] = "Something answered, and its description has no title."
    elif title != service.title:
        entry["sentence"] = (
            f"{title!r} answered here, and {service.title!r} was expected."
        )
    else:
        entry["state"] = REACHABLE
        if version is None:
            entry["sentence"] = f"{title} answered and states no version."
        elif version == "":
            entry["sentence"] = f"{title} answered and states an empty version."
        else:
            entry["sentence"] = f"{title} answered and says it is version {version}."
    return entry


def _stated(value: Any) -> str | None:
    """A field as the service stated it: `None` when absent, never a guess."""
    if value is None:
        return None
    return value if isinstance(value, str) else str(value)


def problems(document: Any) -> list[str]:
    """Why this is not a document a reader may render. Empty when it is one."""
    if not isinstance(document, dict):
        return ["the document is not an object"]
    if document.get("schema") != SCHEMA:
        return [
            f"the document says schema {document.get('schema')!r}, "
            f"and this reader knows {SCHEMA!r}"
        ]
    found: list[str] = []
    if not isinstance(document.get("read_at"), str):
        found.append("the document does not say when it was read")
    services = document.get("services")
    if not isinstance(services, list):
        return [*found, "the document carries no list of services"]
    for index, entry in enumerate(services):
        name = entry.get("service") if isinstance(entry, dict) else None
        label = name if isinstance(name, str) else f"entry {index}"
        if not isinstance(entry, dict):
            found.append(f"{label} is not an object")
            continue
        for key in ("service", "address", "asked", "state", "sentence"):
            if not isinstance(entry.get(key), str):
                found.append(f"{label} has no {key}")
        if isinstance(entry.get("state"), str) and entry["state"] not in STATES:
            found.append(f"{label} has state {entry['state']!r}, which is not one")
        if "running" not in entry:
            found.append(f"{label} does not say what is running, even as null")
    return found
