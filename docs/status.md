# Local status

`dossier status` says what is deployed on this machine and whether each thing
answers. It is one reading, published as one document, and every front end
reads that document rather than asking the services again.

```bash
uv run dossier status            # the page, on a terminal
uv run dossier status --once     # the table, printed once
uv run dossier status --json     # the document
```

On a terminal the command opens a page with one row per service: its state,
the address it is expected at, and a sentence. The page reads again on an
interval (`--interval`, in seconds) and on `r`, says how old the reading on
screen is, and quits on `q`. When the output is a pipe, or with `--once`, the
same rows are printed once as plain text and the command exits.

The command exits zero whenever the reading was taken. A service that is down
is a row, and is not a failure of the command.

## What is asked

Each service is asked one question: `GET /openapi.json`, on loopback, with a
short timeout (`--timeout`, in seconds). Every service on the roster serves
that path, and it carries the two things a reader needs: a title, which says
which service answered, and a version, which says what it is running.

Nothing else is sent. The reading starts nothing, stops nothing, and writes
nothing at any service, and a redirect is reported and not followed.

## The three states

| State | Meaning |
|---|---|
| `reachable` | It answered, the answer was read, and its title is the one expected at that address. |
| `unreachable` | Nothing answered: the connection was refused, or the timeout passed. |
| `unreadable` | Something answered and it is not what was expected: another status, a body that is not a description, or another service's title. |

`unreadable` exists because a port that answers proves that something is
listening and not which thing. Two services on the roster default to the same
port; the title is what tells them apart, and the one that is not there is
reported as `unreadable` with the name of the one that is.

## The services

The roster is `dossier.loop.LOCAL`, and it is the only list. Each service has
a variable that moves the port it is looked for on; the host is always
loopback.

| Service | Clone | Title expected | Moved by |
|---|---|---|---|
| harness | `qmcp` | `QMCP Server` | `DOSSIER_HARNESS_PORT` |
| maps | `codecartographer` | `codecarto` | `CODECARTO_PORT` |
| speech | `joe` | `Joe API` | `JOE_PORT` |
| video | `alfred` | `Alfred API` | `ALFRED_PORT` |
| models | `apothecary` | `Apothecary API` | `APOTHECARY_PORT` |
| panel | `dossier` | `Dossier API` | `DOSSIER_PORT` |

`apothecary` reads no port variable of its own. `APOTHECARY_PORT` moves where
dossier looks for it, and its `--port` moves where it serves.

## The document

`dossier status --json` prints it, and a served dossier answers
`GET /status/local` with it, read at the moment of the request.

The example below is one reading of four services: one reachable with a
version, one reachable that states no version, one address where another
service answered, and one where nothing did.

```json
{
  "schema": "dossier.local-status/1",
  "read_at": "2026-01-02T03:04:05Z",
  "read_by": {
    "name": "dossier",
    "version": "0.1.0"
  },
  "method": "GET",
  "timeout_seconds": 2.0,
  "services": [
    {
      "service": "harness",
      "repository": "harness",
      "address": "http://127.0.0.1:3141",
      "asked": "http://127.0.0.1:3141/openapi.json",
      "moved_by": "DOSSIER_TEST_PORT_NOBODY_SETS",
      "start": "start harness",
      "expected_title": "QMCP Server",
      "state": "reachable",
      "sentence": "QMCP Server answered and says it is version 0.1.0.",
      "http_status": 200,
      "running": {
        "title": "QMCP Server",
        "version": "0.1.0"
      }
    },
    {
      "service": "maps",
      "repository": "maps",
      "address": "http://127.0.0.1:2718",
      "asked": "http://127.0.0.1:2718/openapi.json",
      "moved_by": "DOSSIER_TEST_PORT_NOBODY_SETS",
      "start": "start maps",
      "expected_title": "codecarto",
      "state": "reachable",
      "sentence": "codecarto answered and states no version.",
      "http_status": 200,
      "running": {
        "title": "codecarto",
        "version": null
      }
    },
    {
      "service": "speech",
      "repository": "speech",
      "address": "http://127.0.0.1:8000",
      "asked": "http://127.0.0.1:8000/openapi.json",
      "moved_by": "DOSSIER_TEST_PORT_NOBODY_SETS",
      "start": "start speech",
      "expected_title": "Joe API",
      "state": "unreadable",
      "sentence": "'Apothecary API' answered here, and 'Joe API' was expected.",
      "http_status": 200,
      "running": {
        "title": "Apothecary API",
        "version": "0.1.0"
      }
    },
    {
      "service": "panel",
      "repository": "panel",
      "address": "http://127.0.0.1:1618",
      "asked": "http://127.0.0.1:1618/openapi.json",
      "moved_by": "DOSSIER_TEST_PORT_NOBODY_SETS",
      "start": "start panel",
      "expected_title": "Dossier API",
      "state": "unreachable",
      "sentence": "Nothing answered: the connection was refused.",
      "http_status": null,
      "running": null
    }
  ]
}
```

The same document as `dossier status --once` prints it:

```text
local status, read 2026-01-02T03:04:05Z
service  state        address                what it said
harness  reachable    http://127.0.0.1:3141  QMCP Server answered and says it is version 0.1.0.
maps     reachable    http://127.0.0.1:2718  codecarto answered and states no version.
speech   unreadable   http://127.0.0.1:8000  'Apothecary API' answered here, and 'Joe API' was expected.
panel    unreachable  http://127.0.0.1:1618  Nothing answered: the connection was refused.
```

### The fields

At the top:

| Field | Value |
|---|---|
| `schema` | `dossier.local-status/1`. A reader that does not know the value stops and says so. |
| `read_at` | When the reading was taken, in UTC. A reader shows it, or the age counted from it. |
| `read_by` | The name and version of what took the reading. |
| `method` | The HTTP method used for every probe. Always `GET`. |
| `timeout_seconds` | How long each service was given. |
| `services` | One entry per service, in roster order. An empty list is a reading of no services; a missing list is not a document. |

In each entry:

| Field | Value |
|---|---|
| `service` | The role, unique within the document. |
| `repository` | The clone the service is started from. |
| `address` | Where the service is expected. |
| `asked` | The exact URL the probe was sent to. |
| `moved_by` | The environment variable that moves the port. |
| `start` | The command that starts the service, in its own clone. |
| `expected_title` | The title that makes an answer at this address `reachable`. |
| `state` | `reachable`, `unreachable` or `unreadable`. |
| `sentence` | One plain sentence saying what happened. |
| `http_status` | The status of the answer, or `null` when nothing answered in HTTP. |
| `running` | What the answer says is running, or `null`. |

### `null` is not empty

`null` means not known, and it is a different value from a known empty one.

- `running: null` means no description was read, so nothing is known about
  what is running. It is `null` for every `unreachable` entry, and for an
  `unreadable` one whose answer is not a description.
- `running` as an object means a description was read. Its `title` and
  `version` are each the string the service stated, or `null` when the
  description states none. A stated empty string stays an empty string.
- An `unreadable` entry carries `running` when another service answered, so
  the reader can name it.

No service on the roster states a commit in the description asked for, so the
document carries none.

## What a reader of the document does

A reader renders: it draws `state`, `address` and `sentence` as the document
gives them and shows `read_at` or the age counted from it. It does not probe a
service to confirm an entry, and it does not derive a state the entry does not
carry. `dossier.status_view` and `dossier.status_page` are the two readers
here, and neither imports an HTTP client.

## What the reading does not say

- **Whether a reachable service works.** The reading asks a service what it
  is, and nothing about whether it can do its job.
- **Which process holds a port.** An `unreadable` entry names the service
  that answered only when that service describes itself.
- **Anything about another machine.** Every address is loopback.
