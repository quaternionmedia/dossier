"""The local status reading, its document, and the plain table over it.

Three states and the line between them are the subject. `reachable` means the
answer was read and names the service expected; `unreachable` means nothing
answered; `unreadable` means something answered and it is not that. A reading
that folds the last two together reports a port another service holds as a
service that is down.

Most of these take the reading through `httpx.MockTransport`. The ones marked
`network` open real sockets, on loopback only, against stubs the test starts
and ports the test holds.
"""

from __future__ import annotations

import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from dossier import loop, status, status_view
from dossier.api.main import app
from dossier.cli import cli
from tests import status_documents as docs
from tests.status_documents import HARNESS, description, reading, service
from tests.structural import repo_root


def only(handler, svc=HARNESS, timeout: float = 2.0) -> dict:
    """The single entry a one-service reading produces."""
    return reading(handler, services=(svc,), timeout=timeout)["services"][0]


# --- the three states ---------------------------------------------------------


def test_an_answer_naming_the_service_is_reachable_and_carries_what_it_said():
    entry = only(lambda request: description("QMCP Server", version="0.1.0"))

    assert entry["state"] == "reachable"
    assert entry["address"] == "http://127.0.0.1:3141"
    assert entry["asked"] == "http://127.0.0.1:3141/openapi.json"
    assert entry["http_status"] == 200
    assert entry["running"] == {"title": "QMCP Server", "version": "0.1.0"}
    assert entry["sentence"] == "QMCP Server answered and says it is version 0.1.0."


def test_a_refused_connection_is_unreachable_and_nothing_is_known():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    entry = only(refuse)

    assert entry["state"] == "unreachable"
    assert entry["sentence"] == "Nothing answered: the connection was refused."
    assert entry["asked"] == "http://127.0.0.1:3141/openapi.json"
    assert entry["http_status"] is None
    assert entry["running"] is None


def test_a_timeout_is_unreachable_and_says_how_long_was_waited():
    def hang(request):
        raise httpx.ReadTimeout("slow", request=request)

    entry = only(hang, timeout=0.5)

    assert entry["state"] == "unreachable"
    assert entry["sentence"] == "Nothing answered within 0.5 seconds."
    assert entry["running"] is None


def test_another_status_is_unreadable_and_the_status_is_carried():
    entry = only(lambda request: httpx.Response(500, text="boom"))

    assert entry["state"] == "unreadable"
    assert entry["http_status"] == 500
    assert entry["running"] is None
    assert "HTTP 500" in entry["sentence"]


def test_a_body_that_is_not_json_is_unreadable():
    entry = only(lambda request: httpx.Response(200, text="<html>hello</html>"))

    assert entry["state"] == "unreadable"
    assert entry["http_status"] == 200
    assert entry["running"] is None
    assert entry["sentence"] == "Something answered, and what it sent is not JSON."


@pytest.mark.parametrize("body", [{}, [], {"info": "a string"}, "text", 7])
def test_json_of_another_shape_is_unreadable(body):
    entry = only(lambda request: httpx.Response(200, json=body))

    assert entry["state"] == "unreadable"
    assert entry["running"] is None
    assert "not a service description" in entry["sentence"]


def test_another_service_on_the_port_is_unreadable_and_is_named():
    """The case a reachability check reports as healthy."""
    entry = only(lambda request: description("Joe API", version="2.0"))

    assert entry["state"] == "unreadable"
    assert entry["running"] == {"title": "Joe API", "version": "2.0"}
    assert entry["sentence"] == (
        "'Joe API' answered here, and 'QMCP Server' was expected.")


def test_a_description_with_no_title_is_unreadable():
    entry = only(lambda request: description(version="1.0"))

    assert entry["state"] == "unreadable"
    assert entry["running"] == {"title": None, "version": "1.0"}
    assert entry["sentence"] == "Something answered, and its description has no title."


def test_a_redirect_is_unreadable_and_is_not_followed():
    seen = []

    def redirect(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={"location": "http://example.com/"})

    entry = only(redirect)

    assert entry["state"] == "unreadable"
    assert entry["http_status"] == 307
    assert seen == ["http://127.0.0.1:3141/openapi.json"]


# --- null is not empty --------------------------------------------------------


def test_a_version_nobody_stated_is_null_and_an_empty_one_is_empty():
    unstated = only(lambda request: description("QMCP Server"))
    empty = only(lambda request: description("QMCP Server", version=""))

    assert unstated["state"] == empty["state"] == "reachable"
    assert unstated["running"]["version"] is None
    assert empty["running"]["version"] == ""
    assert unstated["sentence"] == "QMCP Server answered and states no version."
    assert empty["sentence"] == "QMCP Server answered and states an empty version."


def test_an_unread_description_is_null_and_not_an_empty_one():
    """`running: null` is nothing known; `{}`-like values are something read."""
    unreachable = docs.example()["services"][3]
    unversioned = docs.example()["services"][1]

    assert unreachable["running"] is None
    assert unversioned["running"] == {"title": "codecarto", "version": None}


# --- every probe is a read ----------------------------------------------------


def test_each_service_is_asked_once_with_get_on_loopback():
    seen = []

    def record(request):
        seen.append((request.method, request.url.host, request.url.path,
                     request.content))
        return description("nobody")

    reading(record)

    assert len(seen) == len(docs.EXAMPLE)
    assert {method for method, *_ in seen} == {"GET"}
    assert {host for _, host, *_ in seen} == {"127.0.0.1"}
    assert {path for _, _, path, _ in seen} == {"/openapi.json"}
    assert {body for *_, body in seen} == {b""}


def test_the_reading_module_draws_nothing_and_runs_nothing():
    source = (repo_root() / "src/dossier/status.py").read_text(encoding="utf-8")

    for word in ("textual", "click", "subprocess", "rich", "print("):
        assert word not in source, f"dossier.status mentions {word}"


def test_the_views_ask_no_service_anything():
    for name in ("status_view.py", "status_page.py"):
        source = (repo_root() / "src/dossier" / name).read_text(encoding="utf-8")
        for word in ("httpx", "subprocess", "status.read", "import read"):
            assert word not in source, f"dossier/{name} mentions {word}"


# --- the document -------------------------------------------------------------


def test_the_document_describes_itself():
    document = docs.example()

    assert document["schema"] == "dossier.local-status/1"
    assert document["read_at"] == "2026-01-02T03:04:05Z"
    assert document["method"] == "GET"
    assert document["timeout_seconds"] == 2.0
    assert document["read_by"]["name"] == "dossier"
    assert [e["service"] for e in document["services"]] == [
        "harness", "maps", "speech", "panel"]
    assert status.problems(document) == []


def test_every_entry_carries_every_field_in_every_state():
    fields = {"service", "repository", "address", "asked", "moved_by", "start",
              "expected_title", "state", "sentence", "http_status", "running"}

    for entry in docs.example()["services"]:
        assert set(entry) == fields
        assert entry["state"] in status.STATES
        assert entry["sentence"].endswith(".")


def test_the_roster_read_by_default_is_the_one_the_loop_declares(monkeypatch):
    """One list. A second one here would drift from `dossier.loop`."""
    for declared in loop.LOCAL:
        monkeypatch.delenv(declared.env_var, raising=False)

    document = reading(lambda request: description("nobody"), services=loop.LOCAL)

    assert [(e["service"], e["address"]) for e in document["services"]] == [
        (s.role, f"http://127.0.0.1:{s.default_port}") for s in loop.LOCAL]
    assert set(loop.LOOP) <= set(loop.LOCAL)


def test_a_port_variable_moves_where_a_service_is_asked(monkeypatch):
    monkeypatch.setenv(loop.HARNESS.env_var, "31410")

    entry = only(lambda request: description("QMCP Server"), svc=loop.HARNESS)

    assert entry["address"] == "http://127.0.0.1:31410"
    assert entry["moved_by"] == "DOSSIER_HARNESS_PORT"


def test_the_worked_example_in_the_docs_is_the_document_the_reading_emits():
    page = (repo_root() / "docs/status.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", page, re.DOTALL)

    assert len(blocks) == 1, "docs/status.md carries one worked example"
    assert json.loads(blocks[0]) == docs.example()
    assert blocks[0] == json.dumps(docs.example(), indent=2) + "\n"


def test_the_table_in_the_docs_is_the_table_the_example_draws():
    page = (repo_root() / "docs/status.md").read_text(encoding="utf-8")

    assert status_view.table(docs.example()) in page


@pytest.mark.parametrize("broken, said", [
    ([], "not an object"),
    ({"schema": "dossier.local-status/2", "services": []}, "schema"),
    ({"schema": status.SCHEMA, "read_at": "x"}, "no list of services"),
    ({"schema": status.SCHEMA, "read_at": "x", "services": [
        {"service": "a", "address": "b", "asked": "c", "state": "up",
         "sentence": "d", "running": None}]}, "state 'up'"),
    ({"schema": status.SCHEMA, "read_at": "x", "services": [
        {"service": "a", "address": "b", "asked": "c", "state": "reachable",
         "sentence": "d"}]}, "even as null"),
])
def test_a_document_of_another_shape_is_named_as_one(broken, said):
    found = status.problems(broken)

    assert found and said in " ".join(found)


# --- the plain table ----------------------------------------------------------


def test_the_table_has_a_row_for_each_service_in_the_documents_words():
    document = docs.example()
    document["services"][0]["sentence"] = "A sentence only this document has."
    document["services"][0]["address"] = "http://somewhere.invalid:1"

    lines = status_view.table(document).splitlines()

    assert lines[0] == "local status, read 2026-01-02T03:04:05Z"
    assert lines[1].split() == ["service", "state", "address", "what", "it", "said"]
    assert len(lines) == 2 + len(document["services"])
    for line, entry in zip(lines[2:], document["services"], strict=True):
        assert line.split()[:3] == [
            entry["service"], entry["state"], entry["address"]]
        assert line.endswith(entry["sentence"])


def test_no_services_is_said_and_a_missing_list_is_refused():
    empty = {**docs.example(), "services": []}
    missing = {k: v for k, v in docs.example().items() if k != "services"}

    assert "no services are listed" in status_view.table(empty)
    assert "not a local status document" in status_view.table(missing)
    assert "no services are listed" not in status_view.table(missing)


def test_a_document_with_another_schema_is_not_drawn_as_a_table():
    document = {**docs.example(), "schema": "dossier.local-status/2"}

    drawn = status_view.table(document)

    assert "not a local status document" in drawn
    assert "harness" not in drawn


def test_the_age_is_counted_from_the_documents_own_clock():
    from datetime import timedelta

    document = docs.example()

    assert status_view.age(document, docs.READ_AT) == "read 0s ago"
    assert status_view.age(
        document, docs.READ_AT + timedelta(seconds=75)) == "read 1m ago"
    assert status_view.age(
        document, docs.READ_AT + timedelta(hours=3)) == "read 3h ago"
    assert "future" in status_view.age(
        document, docs.READ_AT - timedelta(seconds=5))


# --- the command and the route ------------------------------------------------
#
# The suite's network fixture refuses every connection `httpx.Client` did not
# arrange, so these read a machine on which nothing answers.


def test_the_command_prints_the_document_as_json():
    result = CliRunner().invoke(cli, ["status", "--json"])

    assert result.exit_code == 0, result.output
    document = json.loads(result.output)
    assert status.problems(document) == []
    assert [e["service"] for e in document["services"]] == [
        s.role for s in loop.LOCAL]
    assert {e["state"] for e in document["services"]} == {"unreachable"}


def test_without_a_terminal_the_command_prints_the_table_once_and_exits(monkeypatch):
    from dossier import status_page

    # A page opened here would wait for a key no pipe sends, so the page is
    # replaced by a note that it was opened.
    opened = []
    monkeypatch.setattr(status_page.StatusApp, "run",
                        lambda self, *a, **k: opened.append(self))

    result = CliRunner().invoke(cli, ["status"])

    assert result.exit_code == 0, result.output
    assert opened == []
    lines = result.output.strip().splitlines()
    assert lines[0].startswith("local status, read ")
    assert len(lines) == 2 + len(loop.LOCAL)
    assert all("unreachable" in line for line in lines[2:])


def test_on_a_terminal_the_command_opens_the_page(monkeypatch):
    from dossier import cli as cli_module
    from dossier import status_page

    opened = []
    monkeypatch.setattr(cli_module, "_stdout_is_a_terminal", lambda: True)
    monkeypatch.setattr(status_page.StatusApp, "run",
                        lambda self, *a, **k: opened.append(self.interval))

    result = CliRunner().invoke(cli, ["status", "--interval", "7"])

    assert result.exit_code == 0, result.output
    assert opened == [7.0]
    assert result.output == ""


@pytest.mark.parametrize("flag, begins", [
    ("--once", "local status, read "),
    ("--json", "{"),
])
def test_on_a_terminal_a_flag_still_prints_once(monkeypatch, flag, begins):
    from dossier import cli as cli_module
    from dossier import status_page

    opened = []
    monkeypatch.setattr(cli_module, "_stdout_is_a_terminal", lambda: True)
    monkeypatch.setattr(status_page.StatusApp, "run",
                        lambda self, *a, **k: opened.append(self))

    result = CliRunner().invoke(cli, ["status", flag])

    assert result.exit_code == 0, result.output
    assert opened == []
    assert result.output.startswith(begins)


def test_the_route_serves_the_same_document_and_only_to_get():
    client = TestClient(app)
    answer = client.get("/status/local")

    assert answer.status_code == 200
    assert status.problems(answer.json()) == []
    assert [e["service"] for e in answer.json()["services"]] == [
        s.role for s in loop.LOCAL]
    assert client.post("/status/local").status_code == 405


# --- real sockets, on loopback ------------------------------------------------


class _Stub(BaseHTTPRequestHandler):
    """Answers `GET` with what the server was given, and records every verb."""

    def do_GET(self):
        self.server.seen.append(("GET", self.path))
        status_code, kind, body = self.server.answer
        self.send_response(status_code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _other(self):
        self.server.seen.append((self.command, self.path))
        self.send_response(405)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _other

    def log_message(self, *args):
        pass


@pytest.fixture()
def stub():
    """Start a stub on a port the system picks; returns `(service, server)`."""
    servers = []

    def start(status_code: int, kind: str, body: bytes, title: str = "Stub API"):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        server.answer = (status_code, kind, body)
        server.seen = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return service("stub", server.server_address[1], title), server

    yield start

    for server in servers:
        server.shutdown()
        server.server_close()


def _described(title: str, version: str) -> bytes:
    return json.dumps({"info": {"title": title, "version": version}}).encode()


@pytest.mark.network
def test_a_stub_that_answers_is_reachable_and_was_only_read(stub):
    svc, server = stub(200, "application/json", _described("Stub API", "9.9"))

    entry = status.read(services=(svc,), timeout=5.0)["services"][0]

    assert entry["state"] == "reachable"
    assert entry["running"] == {"title": "Stub API", "version": "9.9"}
    assert entry["address"] == f"http://127.0.0.1:{svc.default_port}"
    assert server.seen == [("GET", "/openapi.json")]


@pytest.mark.network
def test_a_stub_answering_as_another_service_is_unreadable(stub):
    svc, _ = stub(200, "application/json", _described("Somebody Else", "1"),
                  title="Stub API")

    entry = status.read(services=(svc,), timeout=5.0)["services"][0]

    assert entry["state"] == "unreadable"
    assert entry["running"]["title"] == "Somebody Else"


@pytest.mark.network
@pytest.mark.parametrize("status_code, kind, body", [
    (500, "text/plain", b"boom"),
    (404, "application/json", b'{"detail": "Not Found"}'),
    (200, "text/html", b"<html></html>"),
    (200, "application/json", b"[]"),
])
def test_a_stub_answering_something_else_is_unreadable(stub, status_code, kind,
                                                       body):
    svc, server = stub(status_code, kind, body)

    entry = status.read(services=(svc,), timeout=5.0)["services"][0]

    assert entry["state"] == "unreadable"
    assert entry["http_status"] == status_code
    assert entry["running"] is None
    assert server.seen == [("GET", "/openapi.json")]


@pytest.mark.network
def test_a_port_nothing_listens_on_is_unreachable():
    """Held bound and not listening, so nothing else can take it meanwhile."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
        held.bind(("127.0.0.1", 0))
        svc = service("closed", held.getsockname()[1], "Stub API")

        entry = status.read(services=(svc,), timeout=0.5)["services"][0]

    assert entry["state"] == "unreachable"
    assert entry["sentence"].startswith("Nothing answered")
    assert entry["http_status"] is None
    assert entry["running"] is None


@pytest.mark.network
def test_a_listener_that_never_answers_is_unreachable_by_timeout():
    """Connections are accepted into the backlog and nothing is ever sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen(5)
        svc = service("silent", silent.getsockname()[1], "Stub API")

        entry = status.read(services=(svc,), timeout=0.3)["services"][0]

    assert entry["state"] == "unreachable"
    assert entry["sentence"] == "Nothing answered within 0.3 seconds."
    assert entry["running"] is None


@pytest.mark.network
def test_one_reading_holds_each_state_side_by_side(stub):
    up, _ = stub(200, "application/json", _described("Stub API", "1"))
    wrong, _ = stub(503, "text/plain", b"")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
        held.bind(("127.0.0.1", 0))
        down = service("closed", held.getsockname()[1], "Stub API")

        document = status.read(services=(up, wrong, down), timeout=0.5)

    assert [e["state"] for e in document["services"]] == [
        "reachable", "unreadable", "unreachable"]
    assert status.problems(document) == []
